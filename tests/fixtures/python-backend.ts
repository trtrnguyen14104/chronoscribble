import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';

export const test = base.extend<{ app: { origin: string; launchUrl: string; root: string } }>({
  app: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(), 'chronoscribble-ui-'));
    const child = spawn('python', ['-m', 'apps.local'], {
      env: { ...process.env, CHRONOSCRIBBLE_DATA_DIR: root, CHRONOSCRIBBLE_PORT: '0' },
      windowsHide: true,
      stdio: ['ignore', 'ignore', 'pipe'],
    });
    let stderr = '';
    let failure: Error | undefined;
    child.stderr.setEncoding('utf8').on('data', (chunk: string) => (stderr += chunk));
    child.on('error', (cause) => (failure = cause));
    const closed = new Promise<void>((done) => child.once('close', () => done()));
    try {
      const launcher = join(root, 'launch.html');
      let launchUrl: string | undefined;
      await expect
        .poll(
          async () => {
            if (failure || child.exitCode !== null)
              throw failure ?? new Error(stderr || 'The Python backend exited.');
            const contents = await readFile(launcher, 'utf8').catch(() => '');
            launchUrl = contents.match(/href="([^"]+)"/)?.[1];
            return Boolean(launchUrl);
          },
          { timeout: 15_000 },
        )
        .toBe(true);
      if (!launchUrl) throw new Error('The launcher did not contain a bootstrap URL.');
      await use({ origin: new URL(launchUrl).origin, launchUrl, root });
    } finally {
      if (child.exitCode === null && child.signalCode === null) child.kill();
      await closed;
      if (dirname(resolve(root)) === resolve(tmpdir())) {
        await rm(root, { recursive: true, force: true, maxRetries: 3 });
      }
    }
  },
});

export async function configureFixtureModel(page: Page, origin: string) {
  const fixture = JSON.parse(
    await readFile(new URL('./spec/extraction-vi.valid.json', import.meta.url), 'utf8'),
  );
  const requests: string[] = [];
  let extractionGate: Promise<void> | undefined;
  let resumeExtraction: (() => void) | undefined;
  const provider = createServer(async (request, response) => {
    if (request.method === 'POST' && request.url === '/v1/systemone') {
      response.writeHead(503).end();
      return;
    }
    if (request.method !== 'POST' || request.url !== '/v1/chat/completions') {
      response.writeHead(404).end();
      return;
    }
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk);
    const body = JSON.parse(Buffer.concat(chunks).toString());
    const marker = body.response_format?.json_schema.schema.properties.marker?.enum[0];
    const message = body.messages[1].content;
    let content = 'Chronoscribble';
    if (marker) content = JSON.stringify({ marker });
    else if (message !== 'Say hello.') {
      const envelope = JSON.parse(message);
      const text = envelope.chunk.text as string;
      requests.push(text);
      await extractionGate;
      const nodes = fixture.concepts
        .filter((item: { name: string }) => text.includes(item.name))
        .map(
          (item: { localId: string; name: string; summary: string; evidenceQuotes: string[] }) => {
            const quotes = item.evidenceQuotes.filter((quote) => text.includes(quote));
            return {
              localId: item.localId,
              name: item.name,
              kind: 'concept',
              definition: quotes.length ? item.summary : '',
              md: '',
              quotes: quotes.length ? quotes : [item.name],
              blockId: null,
            };
          },
        );
      const ids = new Set(nodes.map((item: { localId: string }) => item.localId));
      content = JSON.stringify({
        lang: 'vi',
        warnings: [],
        nodes,
        relations: fixture.relations
          .filter(
            (edge: { fromLocalId: string; toLocalId: string }) =>
              ids.has(edge.fromLocalId) && ids.has(edge.toLocalId),
          )
          .map((edge: { fromLocalId: string; toLocalId: string; type: string; label: string }) => ({
            fromLocalId: edge.fromLocalId,
            toLocalId: edge.toLocalId,
            type: edge.type,
            note: edge.label,
          })),
      });
    }
    response.writeHead(200, { 'Content-Type': 'application/json' });
    response.end(
      JSON.stringify({
        choices: [{ finish_reason: 'stop', message: { content } }],
        usage: { prompt_tokens: 12, completion_tokens: 3 },
      }),
    );
  });
  await new Promise<void>((done, reject) => {
    provider.once('error', reject);
    provider.listen(0, '127.0.0.1', done);
  });
  const close = () => {
    resumeExtraction?.();
    return new Promise<void>((done, reject) =>
      provider.close((error) => (error ? reject(error) : done())),
    );
  };
  try {
    const address = provider.address();
    if (!address || typeof address === 'string')
      throw new Error('Missing fixture provider address.');
    const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf'));
    if (!csrf) throw new Error('Bootstrap the browser session before configuring the fixture.');
    const headers = { Origin: origin, 'X-CSRF-Token': csrf };
    const path = `${origin}/api/v1/settings/model`;
    const settings = await page.request.get(path, { headers });
    expect(settings.ok()).toBe(true);
    const baseUrl = `http://127.0.0.1:${address.port}/v1`;
    const data = {
      provider: 'openai_compatible',
      preset: 'custom',
      model: 'fixture',
      baseUrl,
      allowInsecure: false,
      useJev: true,
      jevKey: 'test-classifier',
      classifierConnection: { preset: 'custom', baseUrl, path: '/systemone', model: 'fixture-jev' },
      autoAnalyze: false,
    };
    const saved = await page.request.patch(path, {
      data,
      headers: { ...headers, 'If-Match': `"${(await settings.json()).revision}"` },
    });
    expect(saved.ok()).toBe(true);
    const probe = await page.request.post(`${path}/test`, {
      headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    });
    expect(probe.ok()).toBe(true);
    expect(await probe.json()).toMatchObject({ classifierError: 'MODEL_PROVIDER_BUSY' });
    return {
      requests,
      close,
      paragraph: fixture.concepts[0].evidenceQuotes[0] as string,
      pauseExtraction() {
        extractionGate = new Promise<void>((resolve) => {
          resumeExtraction = resolve;
        });
        return () => resumeExtraction?.();
      },
    };
  } catch (error) {
    await close();
    throw error;
  }
}

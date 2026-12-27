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
  let failProbe = false;
  let extractionGate: Promise<void> | undefined;
  let resumeExtraction: (() => void) | undefined;
  const provider = createServer(async (request, response) => {
    if (
      request.method !== 'POST' ||
      !['/v1/chat/completions', '/v1/systemone'].includes(request.url ?? '')
    ) {
      response.writeHead(404).end();
      return;
    }
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk);
    const body = JSON.parse(Buffer.concat(chunks).toString());
    if (request.url === '/v1/systemone') {
      if (body.questions?.check) {
        if (failProbe) {
          failProbe = false;
          response.writeHead(503).end();
          return;
        }
        response.writeHead(200, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify({ answers: { check: { noul: 1 } } }));
        return;
      }
      const labels: Record<string, string> = {
        content: 'content',
        boundary: 'same_topic',
        identity: 'different_idea',
        relation: 'no_relation',
      };
      const answers = Object.fromEntries(
        Object.entries(body.questions ?? {}).map(([id, question]) => {
          if (id.startsWith('start_')) return [id, { noul: 0 }];
          const choice = id.startsWith('type_') ? 'paragraph' : labels[id.split(':')[0]];
          const criteria = Object.keys((question as { criteria: object }).criteria);
          return [
            id,
            {
              choice,
              probabilities: Object.fromEntries(
                criteria.map((key) => [key, Number(key === choice)]),
              ),
            },
          ];
        }),
      );
      response
        .writeHead(200, { 'Content-Type': 'application/json' })
        .end(JSON.stringify({ answers }));
      return;
    }
    const marker = body.response_format?.json_schema.schema.properties.marker?.enum[0];
    const message = body.messages[1].content;
    let content = 'Chronoscribble';
    if (marker) content = JSON.stringify({ marker });
    else if (message !== 'Say hello.') {
      const envelope = JSON.parse(message);
      if (envelope.task === 'semantic_write') {
        requests.push(
          envelope.ideas
            .flatMap((idea: { excerpts: { text: string }[] }) =>
              idea.excerpts.map((item) => item.text),
            )
            .join('\n'),
        );
        await extractionGate;
        content = JSON.stringify({
          notes: envelope.ideas.map((idea: { id: string; excerpts: { text: string }[] }) => {
            const text = idea.excerpts[0].text;
            return {
              id: idea.id,
              title: text.startsWith('MQTT') ? 'MQTT' : text.slice(0, 80),
              summary: text.slice(0, 400),
              markdown: '',
            };
          }),
        });
      }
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
    expect(await probe.json()).toMatchObject({ classifier: 'jev' });
    return {
      requests,
      close,
      failNextJevProbe() {
        failProbe = true;
      },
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

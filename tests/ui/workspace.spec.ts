import { expect, type Page } from '@playwright/test';
import { test } from '../fixtures/python-backend.ts';
import { setUiLanguage } from '../fixtures/ui-language.ts';

async function topicCreator(page: Page, origin: string) {
  const notebookId = new URL(page.url()).hash.split('/')[2];
  const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf') ?? '');
  return async (name: string, parentId?: string) => {
    const response = await page.request.post(
      origin + '/api/v1/notebooks/' + notebookId + '/topics',
      {
        headers: {
          Origin: origin,
          'X-CSRF-Token': csrf,
          'Idempotency-Key': crypto.randomUUID(),
        },
        data: { name, parentId, sourceIds: [], conceptIds: [] },
      },
    );
    expect(response.status()).toBe(201);
    return (await response.json()).id as string;
  };
}

test('a refresh cannot silently rebase a note or summary over another edit', async ({
  page,
  app,
}) => {
  await page.goto(app.launchUrl);
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Concurrent edits');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Start with a document' }).waitFor();
  const root = new URL(page.url()).hash;
  const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf') ?? '');
  const headers = { Origin: app.origin, 'X-CSRF-Token': csrf };
  const url = app.origin + '/api/v1/notebooks/' + root.split('/')[2] + '/concepts';
  const created = await page.request.post(url, {
    headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
    data: { names: { en: 'Alpha' }, contentStatus: 'mentioned_only', userNote: 'Original' },
  });
  expect(created.status()).toBe(201);
  const { id, revision } = await created.json();
  await page.goto(app.origin + '/' + root + '/c/' + id);
  await page.reload();
  await page.getByText('Edit note', { exact: true }).click();
  const note = page.getByRole('textbox', { name: 'Your notes', exact: true });
  await note.fill('My draft');
  await page.getByText('Review sources and manage concept', { exact: true }).click();
  await page.getByRole('button', { name: 'Edit summary' }).click();
  const summary = page.getByRole('textbox', { name: 'Summary', exact: true });
  await summary.fill('Draft summary');
  const other = await page.request.patch(url + '/' + id, {
    headers: { ...headers, 'If-Match': '"' + revision + '"' },
    data: { userNote: 'New note', summary: 'New summary', summaryLang: 'en' },
  });
  expect(other.status()).toBe(200);
  for (const name of ['Save changes', 'Save summary', 'Save changes']) {
    const response = page.waitForResponse(
      (r) => r.url() === url + '/' + id && r.request().method() === 'PATCH',
    );
    await page.getByRole('button', { name, exact: true }).click();
    expect((await response).status()).toBe(409);
    await expect(page.locator('.knowledge-personal')).toContainText('New note');
    await expect(note).toHaveValue('My draft');
    await expect(summary).toHaveValue('Draft summary');
  }
  await page.getByRole('button', { name: 'Discard draft and use latest note' }).click();
  await page.getByText('Edit note', { exact: true }).click();
  await expect(note).toHaveValue('New note');
  const latest = await (await page.request.get(url + '/' + id, { headers })).json();
  expect(latest.userNote).toBe('New note');
  expect(latest.contents[0].summary).toBe('New summary');
});

test('Vietnamese concept accents and review counts fit the graph controls', async ({
  page,
  app,
}, testInfo) => {
  await page.goto(app.launchUrl);
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Điều khoản');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Start with a document' }).waitFor();
  const root = new URL(page.url()).hash;
  const title = 'R15 - Điều khoản giới hạn theo yêu cầu, năng lực, booking và giá trị ròng';
  const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf') ?? '');
  const created = await page.request.post(
    app.origin + '/api/v1/notebooks/' + root.split('/')[2] + '/concepts',
    {
      headers: { Origin: app.origin, 'X-CSRF-Token': csrf, 'Idempotency-Key': crypto.randomUUID() },
      data: {
        names: { vi: title.normalize('NFD') },
        contentStatus: 'mentioned_only',
        userNote: '',
      },
    },
  );
  expect(created.status()).toBe(201);
  const { id } = await created.json();
  // Only the review counter needs the queue. No model connection is needed.
  await page.route('**/notebooks/*/sources?*', async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.items = Array.from({ length: 71 }, (_, i) => ({
      id: crypto.randomUUID(),
      title: 'Draft ' + i,
      kind: 'text',
      status: 'ready',
      analysis: {
        reviewPending: true,
        state: 'succeeded',
        progress: { completed: 1, total: 1, stage: 'done' },
      },
    }));
    await route.fulfill({ response, json });
  });
  await page.goto(app.origin + '/' + root + '/c/' + id);
  await page.reload();
  const heading = page.locator('.concept-editor h2');
  const nav = page.locator('.dock-nav');
  await expect(nav.locator('b')).toHaveText('71');
  await expect(heading).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await expect(heading).toHaveCSS('font-family', /Source Serif 4/);
  await heading.screenshot({ path: testInfo.outputPath('title.png') });
  await nav.getByRole('button', { name: 'More tools' }).hover();
  await page.screenshot({ path: testInfo.outputPath('dock.png') });
  await expect(heading).toHaveText(title);
  await expect(page.locator('.hub-label')).toContainText('Điều');
  for (const lang of ['en', 'vi'] as const) {
    if (lang === 'vi') await setUiLanguage(page, lang);
    const panel = page.getByRole('button', {
      name: lang === 'vi' ? 'Vùng chi tiết' : 'Details panel',
      exact: true,
    });
    await expect(nav.locator('b')).toHaveText('71');
    for (const open of [true, false]) {
      if ((await panel.getAttribute('aria-pressed')) !== String(open)) await panel.click();
      for (const width of [1440, 1280, 1201, 1120, 1051, 950, 821, 768, 390, 320]) {
        await page.setViewportSize({ width, height: 900 });
        if (lang === 'vi' && (open ? [1440, 1120, 950, 821] : [390, 320]).includes(width)) {
          await nav.screenshot({ path: testInfo.outputPath('nav-vi-' + width + '.png') });
        }
        const clipped = await nav.evaluate((bar) => {
          const bounds = bar.getBoundingClientRect();
          return Array.from(bar.querySelectorAll(':scope > *, b')).some((element) => {
            const r = element.getBoundingClientRect();
            return (
              r.width > 0 &&
              (r.left < bounds.left + 4 ||
                r.right > bounds.right - 4 ||
                r.top < bounds.top ||
                r.bottom > bounds.bottom)
            );
          });
        });
        expect(clipped, lang + ' width=' + width + ' open=' + open).toBe(false);
        if (!open) {
          const zoom = (await page.locator('.graph-controls').boundingBox())!;
          const search = (await page.locator('.graph-search').boundingBox())!;
          expect(search.x + search.width <= zoom.x || zoom.y + zoom.height <= search.y).toBe(true);
        }
      }
      await page.setViewportSize({ width: 1440, height: 900 });
    }
    await nav.getByRole('button', { name: lang === 'vi' ? 'Công cụ khác' : 'More tools' }).click();
    await expect(page.locator('.more-tools')).toBeVisible();
    await page.keyboard.press('Escape');
  }
});

test('local icon choices, graph views and responsive workspace', async ({
  page,
  app,
}, testInfo) => {
  await page.goto(app.launchUrl);
  const snap = async (name: string) => {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: testInfo.outputPath(name + '.png'), animations: 'disabled' });
  };
  await page.getByRole('heading', { name: 'Notebooks', exact: true }).waitFor();
  await snap('library-new');
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Computer networks');
  await snap('dialog');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Start with a document' }).waitFor();
  await snap('start');
  const add = await topicCreator(page, app.origin);
  const mqtt = await add('MQTT');
  const js = await add('Node.js');
  const history = await add('Lịch sử');
  await add('Sinh học');
  for (const title of ['Publish/Subscribe', 'Broker', 'Topics', 'QoS']) await add(title, mqtt);
  await add('TypeScript', js);
  await add('Việt Nam', history);
  await page.reload();
  const graph = page.getByRole('region', { name: 'Knowledge graph' });
  const getNode = (name: string) => graph.locator('.graph-node').filter({ hasText: name }).first();
  await expect(getNode('MQTT').locator('[data-icon="s-mqtt"]')).toBeVisible();
  await expect(getNode('Lịch sử').locator('[data-icon="p-bank"]')).toBeVisible();
  await expect(getNode('Node.js').locator('[data-icon="s-nodedotjs"]')).toBeVisible();
  await snap('all');
  await page.keyboard.press('Control+k');
  const quick = page.getByRole('dialog');
  await expect(quick.getByRole('searchbox')).toBeFocused();
  await quick.getByRole('searchbox').fill('mqtt');
  await expect(quick.getByRole('link', { name: /MQTT/ })).toBeVisible();
  await quick.getByRole('button', { name: 'Topics 1' }).click();
  await snap('search');
  await quick.getByRole('searchbox').press('Enter');
  await expect(quick).toHaveCount(0);
  await expect(graph.getByRole('button', { name: '2', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(getNode('MQTT')).toHaveAttribute('data-main', 'true');
  await page.mouse.move(0, 0);
  await snap('branch');
  await graph.getByRole('button', { name: '1', exact: true }).click();
  await expect(graph.getByRole('button', { name: '1', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await graph.getByRole('button', { name: '3', exact: true }).click();
  await expect(graph.getByRole('button', { name: '3', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await graph.getByRole('button', { name: '2', exact: true }).click();
  await graph.getByRole('button', { name: 'Change icon' }).click();
  const picker = page.getByRole('dialog');
  await picker.getByRole('button', { name: 'Simple Icons' }).click();
  await picker.getByRole('searchbox').fill('Python');
  await picker.getByRole('button', { name: 'Python', exact: true }).click();
  await expect(getNode('MQTT').locator('[data-icon="s-python"]')).toBeVisible();
  await page.reload();
  await expect(getNode('MQTT').locator('[data-icon="s-python"]')).toBeVisible();
  await graph.getByRole('button', { name: 'Change icon' }).click();
  await picker.getByRole('button', { name: 'Automatic' }).click();
  await expect(getNode('MQTT').locator('[data-icon="s-mqtt"]')).toBeVisible();
  await graph.getByRole('button', { name: 'Details panel' }).click();
  await snap('details');
  await graph.getByRole('button', { name: 'Details panel' }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await snap('phone');
  await graph.getByRole('button', { name: 'Go to parent branch' }).click();
  await expect(getNode('Computer')).toHaveAttribute('data-main', 'true');
  await page.setViewportSize({ width: 1440, height: 900 });
  await graph.getByRole('link', { name: 'Topics', exact: true }).click();
  await page.getByRole('button', { name: 'New topic', exact: true }).click();
  const create = page.getByRole('dialog').first();
  await create.getByRole('textbox', { name: 'Name' }).fill('Custom subject');
  await create.getByRole('button', { name: 'Purple' }).click();
  await create.getByRole('button', { name: 'Change icon' }).click();
  const icons = page.getByRole('dialog', { name: 'Node icon' });
  await icons.getByRole('searchbox').fill('âm nhạc');
  await icons.getByRole('button', { name: 'music notes', exact: true }).click();
  await snap('topic-form');
  await create.getByRole('button', { name: 'Save changes' }).click();
  await expect(create).toHaveCount(0);
  await page.getByRole('link', { name: 'Knowledge graph', exact: true }).click();
  await expect(getNode('Custom subject').locator('[data-icon="p-music-notes"]')).toBeVisible();
  await expect(getNode('Custom subject').locator('.graph-node-dot')).toHaveAttribute(
    'fill',
    '#df98ef',
  );
  await graph.getByRole('button', { name: 'Add documents' }).click();
  await page.getByRole('button', { name: 'Paste text' }).click();
  await page.getByLabel('Document title').fill('MQTT essentials');
  await page
    .getByLabel('Content', { exact: true })
    .fill(
      '## Publish and subscribe\n\nA broker receives messages from publishers and forwards them to subscribers matching a topic.',
    );
  await page.getByRole('button', { name: 'Import document' }).click();
  await page.getByRole('link', { name: 'Documents', exact: true }).click();
  const doc = page.getByRole('link', { name: /MQTT essentials/ });
  await expect(doc).toBeVisible();
  await snap('documents');
  await doc.click();
  await page.getByRole('article', { name: 'MQTT essentials' }).waitFor();
  await snap('reader');
  await page.getByRole('link', { name: 'Recent activity' }).click();
  await expect(page.getByRole('heading', { name: 'Analysis progress' })).toBeVisible();
  await snap('activity');
  await page.getByRole('link', { name: 'Knowledge review' }).click();
  await expect(page.getByRole('heading', { name: 'No drafts to review.' })).toBeVisible();
  await page.getByRole('link', { name: 'Chronoscribble' }).click();
  await page.getByRole('heading', { name: 'Computer networks' }).waitFor();
  await expect(page.getByRole('link', { name: /MQTT essentials/ })).toBeVisible();
  await snap('library');
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Ollama (local)', exact: true }).click();
  await snap('settings');
});

test('partial semantic runs present one quota notice and contextual quoted passages', async ({
  page,
  app,
}) => {
  await page.goto(app.launchUrl);
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Lab');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('main').getByRole('button', { name: 'Add documents' }).first().click();
  await page.getByRole('button', { name: 'Paste text' }).click();
  await page.getByLabel('Document title').fill('Review log');
  await page.getByLabel('Content', { exact: true }).fill('Pending\n'.repeat(14));
  await page.getByRole('button', { name: 'Import document' }).click();
  await page.route('**/sources/*/analysis', async (route) => {
    const response = await route.fetch();
    const base = await response.json();
    await route.fulfill({
      response,
      json: {
        ...base,
        canAnalyze: true,
        semanticEngine: 'jev',
        publishedNotes: 9,
        timings: { prepareMs: 1230, decideMs: 6100, writeMs: 9470 },
        usage: { requests: 12, inputTokens: 500, outputTokens: 180, unreported: 1 },
        semanticRevisionId: crypto.randomUUID(),
        interruptedStage: 'writing',
        missing: Array.from({ length: 7 }, (_, index) => ({
          chunkId: crypto.randomUUID(),
          index,
          code: 'MODEL_QUOTA',
          sections: [],
          unclassified: [0, 8].map((start) => ({
            start,
            end: start + 7,
            text: 'Pending',
            context: 'Decision ' + (2 * index + 1 + start / 8),
          })),
        })),
      },
    });
  });
  await page.getByRole('link', { name: 'Documents', exact: true }).click();
  await page.getByRole('link', { name: /Review log/ }).click();
  const panel = page.getByRole('region', { name: 'Document analysis' });
  await expect(panel.getByText(/Quota exhausted/)).toHaveCount(1);
  await expect(panel.getByText(/9 notes in the graph/)).toBeVisible();
  await expect(panel.getByText(/12 requests.*Writing 9.5s.*180 output tokens/)).toBeVisible();
  await panel.getByText('Unclassified (14)').click();
  await expect(panel.getByRole('link', { name: 'Pending' })).toHaveCount(12);
  await panel.getByRole('button', { name: /Show more/ }).click();
  await expect(panel.getByText(/Chunk 7 · Decision 14/)).toBeVisible();
  await expect(panel.getByRole('link', { name: 'Pending' })).toHaveCount(14);
});

test('wide notebooks keep labels legible and open peers beyond the first 200', async ({
  page,
  app,
}) => {
  await page.goto(app.launchUrl);
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Distributed systems');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Start with a document' }).waitFor();
  const add = await topicCreator(page, app.origin);
  for (let i = 1; i <= 205; i++)
    await add('Chủ đề ' + String(i).padStart(3, '0') + ' · hệ thống phân tán');
  await page.reload();
  const graph = page.getByRole('region', { name: 'Knowledge graph' });
  const groups = graph.locator('.graph-node[data-kind="section"]');
  await groups.first().waitFor();
  await page.evaluate(() => document.fonts.ready);
  async function checkReadability() {
    await expect
      .poll(() =>
        graph.locator('.graph-node').evaluateAll((nodes) => {
          if (nodes.length < 2) return false;
          const boxes = nodes.map((n) => n.getBoundingClientRect());
          const frame = nodes[0].closest('svg')!.getBoundingClientRect();
          return nodes.every((node, index) => {
            const a = boxes[index];
            return (
              a.left >= frame.left &&
              a.right <= frame.right &&
              a.top >= frame.top &&
              a.bottom <= frame.bottom &&
              boxes
                .slice(index + 1)
                .every(
                  (b) =>
                    b.left >= a.right ||
                    b.right <= a.left ||
                    b.top >= a.bottom ||
                    b.bottom <= a.top,
                ) &&
              [...node.querySelectorAll('text')].every(
                (t) => parseFloat(getComputedStyle(t).fontSize) * t.getScreenCTM()!.a >= 11.99,
              )
            );
          });
        }),
      )
      .toBe(true);
  }
  await checkReadability();
  await groups.last().press('Enter');
  await expect(graph.locator('.section-back')).toBeVisible();
  const next = graph.getByRole('button', { name: 'Next page' });
  await next.click();
  await checkReadability();
  const last = graph.getByRole('button', { name: 'Chủ đề 205 · hệ thống phân tán', exact: true });
  await expect(last).toBeVisible();
  await last.click();
  await graph.getByRole('button', { name: 'Go to parent branch' }).click();
  await expect(graph.locator('.section-back')).toBeVisible();
  await expect(last).toBeVisible();
  await page.keyboard.press('Backspace');
  await groups.first().waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(next).toBeEnabled();
  await checkReadability();
  await groups.first().click();
  await expect(graph.locator('.section-back')).toBeVisible();
  await checkReadability();
  const zoomOut = graph.getByRole('button', { name: 'Zoom out' });
  await zoomOut.click();
  await zoomOut.click();
  await expect(groups.first()).toBeVisible();
});

test('a three-level notebook fits the viewport and filters entire branches', async ({
  page,
  app,
}, testInfo) => {
  await page.goto(app.launchUrl);
  await page.getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Computer networks');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Start with a document' }).waitFor();
  const add = await topicCreator(page, app.origin);
  const branches = {
    MQTT: {
      'Pub/Sub': ['Publisher', 'Subscriber'],
      Broker: ['Session', 'Routing table'],
      Topics: ['Topic name', 'Wildcards'],
      QoS: ['At most once', 'At least once', 'Exactly once'],
    },
    HTTP: {
      Request: ['Methods', 'Headers', 'Body'],
      Response: ['Status codes', 'Cookies'],
      Caching: ['ETag', 'Max-age', 'Cache control'],
    },
    WebSocket: { Handshake: ['Upgrade', 'Origin'], Frames: ['Ping', 'Pong', 'Close code'] },
    DNS: { Records: ['Address', 'Alias'], Resolution: ['Resolver', 'Root server'] },
  };
  let count = 1;
  for (const [name, children] of Object.entries(branches)) {
    const parent = await add(name);
    count++;
    for (const [label, items] of Object.entries(children)) {
      const child = await add(label, parent);
      count++;
      for (const item of items) {
        await add(item, child);
        count++;
      }
    }
  }
  await page.reload();
  const graph = page.getByRole('region', { name: 'Knowledge graph' });
  const nodes = graph.locator('.graph-node');
  await expect(nodes).toHaveCount(count);
  await page.evaluate(() => document.fonts.ready);
  const inside = await nodes.evaluateAll((nodes) =>
    nodes.every((node) => {
      const box = node.getBoundingClientRect(),
        outer = node.closest('svg')!.getBoundingClientRect();
      return (
        box.width > 0 &&
        box.left >= outer.left &&
        box.top >= outer.top &&
        box.bottom <= outer.bottom &&
        box.right <= outer.right
      );
    }),
  );
  expect(inside).toBe(true);
  const fit = graph.getByRole('button', { name: 'Fit view' });
  await fit.hover();
  await expect(fit).toHaveCSS('border-radius', '50%');
  const button = (await fit.boundingBox())!;
  const icon = (await fit.locator('svg').boundingBox())!;
  expect(icon.x + icon.width / 2).toBeCloseTo(button.x + button.width / 2);
  expect(icon.y + icon.height / 2).toBeCloseTo(button.y + button.height / 2);
  await page.mouse.move(0, 0);
  await page.screenshot({ path: testInfo.outputPath('network.png'), animations: 'disabled' });
  await graph.getByRole('button', { name: 'Graph filters' }).click();
  await graph.getByRole('checkbox', { name: 'MQTT' }).uncheck();
  await expect(nodes.filter({ hasText: 'Broker' })).toHaveCount(0);
  await expect(nodes.filter({ hasText: 'Headers' })).toHaveCount(1);
  await graph.getByRole('button', { name: 'Reset' }).click();
  await expect(nodes).toHaveCount(count);
});

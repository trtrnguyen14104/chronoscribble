import { expect, type Page } from '@playwright/test';
import { setUiLanguage } from '../fixtures/ui-language.ts';
import AxeBuilder from '@axe-core/playwright';
import { join } from 'node:path';
import { configureFixtureModel, test } from '../fixtures/python-backend.ts';

// The graph starts full-width. Open the inspector before working with the file tree.
async function openNotebookContents(page: Page) {
  const toggle = page.getByRole('button', { name: /^(Details panel|Vùng chi tiết)$/ });
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute('aria-pressed')) === 'false') await toggle.click();
}

test('pasted rich text reads as Markdown while citations use the saved text', async ({
  app,
  page,
}) => {
  await page.goto(app.launchUrl);
  await page.getByRole('main').getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('RAG clipboard');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('main').getByRole('button', { name: 'Add documents' }).first().click();
  await page.getByRole('button', { name: 'Paste text' }).click();
  await page.getByLabel('Document title').fill('Methods');
  const field = page.getByRole('textbox', { name: 'Content', exact: true });
  await field.evaluate((el) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData(
      'text/plain',
      'Hybrid SearchSparse RetrievalMatches identifiersDense Retrieval',
    );
    clipboardData.setData(
      'text/html',
      '<h2>Hybrid Search</h2><ul><li><strong>Sparse Retrieval</strong><ul><li>Matches identifiers</li></ul></li><li>Dense Retrieval</li></ul><table><tr><th>Stage</th><th>Method</th></tr><tr><td>Search</td><td>BM25</td></tr></table><pre>alpha\n\n| a | b |\n| --- | --- |\n| c | d |</pre>',
    );
    el.dispatchEvent(
      new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }),
    );
  });
  await expect(field).toHaveValue(
    /## Hybrid Search\n+\- \*\*Sparse Retrieval\*\*\n +\- Matches identifiers/,
  );
  const comparison = 'Method | Quality | Speed\n--- | --- | ---\nRerank | High\nHybrid | | Fast';
  // Wait for the paste handler's animation frame to restore the caret.
  const pasted = await field.evaluate(
    (element) =>
      new Promise<string>((resolve) =>
        requestAnimationFrame(() => resolve((element as HTMLTextAreaElement).value)),
      ),
  );
  await field.press('Control+End');
  await page.keyboard.insertText(`\n\n${comparison}`);
  await expect(field).toHaveValue(`${pasted}\n\n${comparison}`);
  await page.getByRole('button', { name: 'Import document' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('link', { name: 'Documents', exact: true }).click();
  await page.getByRole('link', { name: /Methods/ }).click();
  const paper = page.getByRole('article', { name: 'Methods', exact: true });
  await expect(paper.getByRole('heading', { name: 'Hybrid Search' })).toBeVisible();
  await expect(paper.locator('li ul li')).toHaveText('Matches identifiers');
  await expect(paper.getByRole('table')).toHaveCount(2);
  await expect(paper.getByRole('cell', { name: 'BM25' })).toBeVisible();
  await expect(paper.getByRole('row', { name: /Rerank/ }).getByRole('cell')).toHaveText([
    'High',
    '',
  ]);
  await expect(paper.getByRole('row', { name: /Hybrid Fast/ }).getByRole('cell')).toHaveText([
    '',
    'Fast',
  ]);
  await expect(paper.locator('pre')).toContainText('| c | d |');
  await page.getByRole('button', { name: 'Citation text', exact: true }).click();
  const citation = paper.getByRole('textbox', { name: 'Methods' });
  await expect(citation).toHaveValue(/^## Hybrid Search/);
  expect(await citation.inputValue()).toContain(comparison);
});

test('confirm document and notebook deletion from the application', async ({ app, page }) => {
  await page.goto(app.launchUrl);
  await page.getByRole('main').getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Notebook to delete');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('main').getByRole('button', { name: 'Add documents' }).first().click();
  await page.getByRole('button', { name: 'Paste text' }).click();
  await page.getByLabel('Document title').fill('Document to delete');
  await page.getByLabel('Content', { exact: true }).fill('Example document contents.');
  await page.getByRole('button', { name: 'Import document' }).click();
  await page.getByRole('link', { name: 'Documents', exact: true }).click();

  const deleteDocument = page.getByRole('button', { name: 'Delete document Document to delete' });
  await deleteDocument.click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toHaveAccessibleName('Delete document');
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(deleteDocument).toBeFocused();
  await page.getByRole('link', { name: /Document to delete/ }).click();
  await deleteDocument.click();
  await dialog.getByRole('button', { name: 'Confirm deletion' }).click();
  await expect(page).toHaveURL(/\/documents$/);
  await expect(page.getByRole('heading', { name: 'Start with a document' })).toBeVisible();

  await page.getByRole('link', { name: 'Chronoscribble' }).click();
  await page.getByRole('button', { name: 'Delete notebook Notebook to delete' }).click();
  await expect(dialog).toHaveAccessibleName('Delete notebook');
  await dialog.getByRole('button', { name: 'Confirm deletion' }).click();
  await expect(page.getByRole('heading', { name: 'Notebook to delete' })).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole('heading', { name: 'Your first notebook starts here.' }),
  ).toBeVisible();
});

test('application-only journey: library → ingest → reader → notes → topics → search → vi/en → responsive', async ({
  app,
  page,
}) => {
  const errors: string[] = [],
    externalRequests: string[] = [];
  const startupModelRequests: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('request', (r) => {
    if (!r.url().startsWith(app.origin) && !r.url().startsWith('data:'))
      externalRequests.push(r.url());
    if (r.url().includes('/settings/model')) startupModelRequests.push(r.url());
  });
  await page.goto(app.launchUrl);
  await expect(page.getByRole('heading', { name: 'Notebooks', exact: true })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: 'Model connection' })).toHaveCount(0);
  await setUiLanguage(page, 'vi');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Sổ kiến thức', exact: true })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  expect(startupModelRequests).toEqual([]);
  await expect(page).not.toHaveURL(/token=/);
  await page
    .getByRole('main')
    .getByRole('button', { name: 'Tạo sổ mới', exact: true })
    .first()
    .click();
  await page.getByLabel('Tên', { exact: true }).fill('Mạng máy tính');
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Mạng máy tính', exact: true })).toBeVisible();
  await page
    .getByRole('main')
    .getByRole('button', { name: 'Thêm tài liệu', exact: true })
    .first()
    .click();
  await page.getByRole('button', { name: 'Dán văn bản', exact: true }).click();
  await page.getByLabel('Tiêu đề tài liệu', { exact: true }).fill('MQTT và Publish/Subscribe');
  await page
    .getByLabel('Nội dung', { exact: true })
    .fill(
      'MQTT là giao thức nhắn tin nhẹ.\n\nPublish/Subscribe kết nối thiết bị thông qua broker.\nĐăng ký chủ đề để nhận thông điệp. 😀\n\n<script>alert("unsafe")</script>',
    );
  await page.getByRole('button', { name: 'Nhập tài liệu', exact: true }).click();
  await expect(page.getByRole('dialog')).not.toBeVisible();
  await openNotebookContents(page);
  await page.getByRole('link', { name: /MQTT và Publish\/Subscribe/ }).click();
  const reader = page.getByRole('textbox', { name: 'MQTT và Publish/Subscribe', exact: true });
  await expect(reader).toHaveValue(/Đăng ký chủ đề/);
  await expect(reader).toHaveValue(/<script>/);
  await reader.focus();
  await reader.press('a');
  await expect(reader).toHaveValue(/^MQTT là/);
  await page.keyboard.press('Control+Home');
  await reader.press('Shift+ArrowRight');
  await reader.press('Shift+ArrowRight');
  await reader.press('Shift+ArrowRight');
  await reader.press('Shift+ArrowRight');
  expect(
    await reader.evaluate((el) => ({
      start: (el as HTMLTextAreaElement).selectionStart,
      end: (el as HTMLTextAreaElement).selectionEnd,
    })),
  ).toEqual({ start: 0, end: 4 });
  await expect(page.getByRole('button', { name: 'Tìm hiểu khái niệm', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: 'Tìm hiểu khái niệm', exact: true }).click();
  await page.getByLabel('Tên', { exact: true }).fill('MQTT');
  await page
    .getByRole('textbox', { name: 'Ghi chú của bạn', exact: true })
    .fill('Ghi chú ban đầu.');
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(page.getByRole('dialog')).not.toBeVisible();
  await page
    .getByRole('region', { name: 'Đồ thị tri thức' })
    .getByRole('button', { name: 'MQTT', exact: true })
    .click();
  await expect(
    page.locator('.knowledge-personal').getByText('Ghi chú ban đầu.', { exact: true }),
  ).toBeVisible();
  await page.getByText('Sửa ghi chú', { exact: true }).click();
  await page
    .getByRole('textbox', { name: 'Ghi chú của bạn', exact: true })
    .fill('Ghi chú đã cập nhật: không tự gộp khái niệm.');
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(
    page
      .locator('.knowledge-personal')
      .getByText('Ghi chú đã cập nhật: không tự gộp khái niệm.', { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page
      .locator('.knowledge-personal')
      .getByText('Ghi chú đã cập nhật: không tự gộp khái niệm.', { exact: true }),
  ).toBeVisible();
  await page
    .getByRole('navigation')
    .getByRole('link', { name: 'Đồ thị tri thức', exact: true })
    .click();
  await page
    .getByRole('main')
    .getByRole('button', { name: 'Tạo chủ đề', exact: true })
    .first()
    .click();
  await page.getByLabel('Tên', { exact: true }).fill('Giao thức nhắn tin');
  await page.getByRole('checkbox', { name: 'MQTT và Publish/Subscribe', exact: true }).check();
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(
    page
      .getByRole('region', { name: 'Đồ thị tri thức' })
      .getByRole('button', { name: /^Giao thức nhắn tin \d+$/ }),
  ).toBeVisible();
  await page
    .getByRole('region', { name: 'Đồ thị tri thức' })
    .getByRole('button', { name: /^Giao thức nhắn tin \d+$/ })
    .click();
  await openNotebookContents(page);
  await expect(page.getByRole('link', { name: /MQTT và Publish\/Subscribe/ })).toBeVisible();
  const search = page.getByRole('textbox', { name: 'Tìm trong sổ kiến thức…', exact: true });
  await search.fill('dang ky');
  await search.press('Enter');
  await expect(
    page.getByRole('heading', { name: 'MQTT và Publish/Subscribe', exact: true }),
  ).toBeVisible();
  await page.getByRole('navigation').getByRole('link', { name: 'Tài liệu', exact: false }).click();
  await page.getByRole('main').getByRole('button', { name: 'Thêm tài liệu', exact: true }).click();
  await page.locator('input[type=file]').setInputFiles([
    {
      name: 'pubsub.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from(
        '# Publish/Subscribe\nPublishers send messages to a broker, which routes them to subscribers.',
      ),
    },
    { name: 'rejected.zip', mimeType: 'application/zip', buffer: Buffer.from('zip') },
  ]);
  await expect(page.locator('.upload-queue li').filter({ hasText: 'rejected.zip' })).toContainText(
    'Choose a text PDF',
  );
  await expect(
    page
      .locator('.upload-queue li')
      .filter({ hasText: 'pubsub.md' })
      .getByText('Đã nhập', { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Đóng', exact: true }).click();
  await page
    .getByRole('navigation')
    .getByRole('link', { name: 'Đồ thị tri thức', exact: true })
    .click();
  await openNotebookContents(page);
  await expect(page.getByRole('link', { name: /pubsub.md/ })).toBeVisible();
  await page.screenshot({ path: 'test-results/dashboard-vi-desktop.png', fullPage: true });
  await expect(page.locator('body')).not.toContainText(
    'Turn scattered documents into a knowledge map',
  );
  await expect(page.getByRole('link', { name: 'Quizzes', exact: true })).toHaveCount(0);
  const a11y = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(
    a11y.violations.map(
      (v) => `${v.id}: ${v.nodes.map((n) => `${n.target}: ${n.failureSummary}`).join(',')}`,
    ),
  ).toEqual([]);
  await setUiLanguage(page, 'en');
  await expect(
    page.getByRole('navigation', { name: 'Notebook contents' }).getByRole('button', {
      name: 'Unfiled documents',
      exact: true,
    }),
  ).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('button', { name: 'Details panel', exact: true }).click();
  await page.screenshot({ path: 'test-results/dashboard-en-desktop.png', fullPage: true });
  for (const [width, height] of [
    [1280, 720],
    [768, 1024],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await expect(page.getByRole('heading', { name: 'Mạng máy tính', exact: true })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    if (width <= 820) {
      await expect
        .poll(() =>
          page.evaluate(() => {
            const controls = document.querySelector('.graph-controls')!.getBoundingClientRect();
            const nodes = Array.from(document.querySelectorAll('.graph-node'));
            return (
              nodes.length > 0 &&
              nodes.every((node) => node.getBoundingClientRect().bottom < controls.top)
            );
          }),
        )
        .toBe(true);
    }
    await page.screenshot({ path: `test-results/dashboard-en-${width}.png`, fullPage: true });
  }
  await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
  await page.getByRole('navigation').getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Model connection', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'OpenAI', exact: true })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Model ID', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'OpenAI', exact: true }).click();
  const modelId = page.getByRole('combobox', { name: 'Model ID', exact: true });
  await expect(modelId).toHaveValue('gpt-6.2-sol');
  await page.getByRole('button', { name: 'Model suggestions', exact: true }).click();
  await expect(page.getByRole('listbox', { name: 'Model ID' }).getByRole('option')).toHaveCount(3);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await expect(page.locator('.toast')).toHaveCount(0);
  await page.screenshot({ path: 'test-results/settings-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
  expect(externalRequests).toEqual([]);
});

test('local model forms load suggestions automatically and accept custom model IDs', async ({
  app,
  page,
}) => {
  await page.route('**/api/v1/settings/model/models', async (route) => {
    const { preset, baseUrl, apiKey } = route.request().postDataJSON();
    expect(apiKey).toBeUndefined();
    if (preset === 'ollama') {
      expect(baseUrl).toBe('http://localhost:11434');
      await route.fulfill({
        json: { models: ['installed/model:latest', 'llama3.2:latest'], source: 'live' },
      });
    } else if (preset === 'lmstudio') {
      expect(preset).toBe('lmstudio');
      expect(baseUrl).toBe('http://localhost:1234/v1');
      await route.abort();
    } else {
      expect(preset).toBe('openrouter');
      expect(baseUrl).toBe('https://openrouter.ai/api/v1');
      await route.fulfill({
        json: { models: ['openrouter/free', 'author/chat:free'], source: 'live' },
      });
    }
  });
  await page.goto(app.launchUrl);
  await page.getByRole('navigation').getByRole('link', { name: 'Settings', exact: true }).click();
  const model = page.getByRole('combobox', { name: 'Model ID', exact: true });
  const options = page.getByRole('listbox', { name: 'Model ID' }).getByRole('option');
  const browse = page.getByRole('button', { name: 'Model suggestions', exact: true });
  await page.getByRole('button', { name: 'Ollama (local)', exact: true }).click();
  await expect(model).toHaveCount(1);
  await browse.click();
  await expect(options).toHaveText(['installed/model:latest', 'llama3.2:latest']);
  await model.fill('llama3.2');
  await expect(options).toHaveText(['llama3.2:latest']);
  await model.press('ArrowDown');
  await model.press('Enter');
  await expect(model).toHaveValue('llama3.2:latest');
  await expect(model).toHaveAttribute('aria-expanded', 'false');
  await browse.click();
  await expect(options).toHaveCount(2);
  await options.first().click();
  await expect(model).toHaveValue('installed/model:latest');

  await page.getByRole('button', { name: 'LM Studio (local)', exact: true }).click();
  await expect(page.getByText('Showing bundled suggestions.', { exact: true })).toBeVisible();
  await browse.click();
  await expect(options.first()).toContainText(
    /qwen\/qwen3.5-9b.*262,144 context tokens.*Vision.*Tool calling/,
  );
  const key = page.getByLabel('Model API key (optional)', { exact: true });
  await expect(key).not.toHaveAttribute('required', '');
  await model.fill('custom/model:latest');
  await page.getByRole('button', { name: 'Save connection', exact: true }).click();
  await expect(page.getByText('Settings saved.', { exact: true })).toBeVisible();
  await expect(model).toHaveValue('custom/model:latest');
  await expect(
    page.getByRole('checkbox', { name: 'Automatically analyze new documents' }),
  ).toBeChecked();
  await expect(page.getByRole('button', { name: 'Test and enable analysis' })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Grant document access' })).toHaveCount(0);

  await page.getByRole('button', { name: 'OpenRouter', exact: true }).click();
  await browse.click();
  await expect(options).toHaveCount(2);
  await expect(options.first()).toHaveAccessibleName('openrouter/free Free Models Router');
  await expect(options.last()).toHaveAccessibleName('author/chat:free');
});

test('a throttled upload shows byte progress before processing and works without a model', async ({
  app,
  page,
}) => {
  await page.goto(app.launchUrl);
  await page
    .getByRole('main')
    .getByRole('button', { name: 'New notebook', exact: true })
    .first()
    .click();
  await page.getByLabel('Name', { exact: true }).fill('Upload progress');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Upload progress', exact: true })).toBeVisible();
  const upload = page.getByRole('main').getByRole('button', { name: 'Add documents', exact: true });
  await upload.click();
  await expect(page.locator('input[type=file]')).toBeEnabled();
  const client = await page.context().newCDPSession(page);
  await client.send('Network.enable');
  await client.send('Network.emulateNetworkConditions', {
    offline: false,
    latency: 10,
    downloadThroughput: -1,
    uploadThroughput: 64 * 1024,
  });
  await page.locator('input[type=file]').setInputFiles({
    name: 'Progress.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('Progress. '.repeat(26_214)),
  });
  const progress = page.getByRole('progressbar', { name: 'Progress.txt' });
  await expect(progress).toBeVisible();
  await expect.poll(async () => Number(await progress.getAttribute('value'))).toBeGreaterThan(0);
  await expect(page.getByText('Imported', { exact: true })).toBeVisible();
});

test('an uploaded PDF has a document node and renders its original page without a model', async ({
  app,
  page,
}) => {
  const external: string[] = [];
  page.on('request', (request) => {
    if (/^https?:/.test(request.url()) && !request.url().startsWith(app.origin))
      external.push(request.url());
  });
  await page.goto(app.launchUrl);
  await page
    .getByRole('main')
    .getByRole('button', { name: 'New notebook', exact: true })
    .first()
    .click();
  await page.getByLabel('Name', { exact: true }).fill('PDF layout');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await page
    .getByRole('main')
    .getByRole('button', { name: 'Add documents', exact: true })
    .first()
    .click();
  await page.locator('input[type=file]').setInputFiles('tests/fixtures/selectable-text.pdf');
  await page.getByRole('button', { name: 'Open document', exact: true }).click();
  const canvas = page.getByRole('img', { name: 'PDF page 1', exact: true });
  await expect(canvas).toBeVisible();
  expect(
    await canvas.evaluate((el) => {
      const canvas = el as HTMLCanvasElement;
      const pixels = canvas.getContext('2d')?.getImageData(0, 0, canvas.width, canvas.height).data;
      return pixels?.some((value, index) => index % 4 === 0 && value < 160);
    }),
  ).toBe(true);
  await page.getByRole('button', { name: 'Citation text', exact: true }).click();
  await expect(
    page.getByRole('textbox', { name: 'selectable-text.pdf', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('navigation')
    .getByRole('link', { name: 'Knowledge graph', exact: true })
    .click();
  await expect(page.locator('[data-kind="source"]')).toHaveCount(1);
  await expect(page.locator('[data-kind="unfiled"]')).toHaveCount(0);
  await page.locator('[data-kind="source"]').click();
  const reading = page.getByRole('region', { name: 'Document content' });
  await expect(reading.getByText('MQTT', { exact: true })).toBeVisible();
  await reading.getByRole('link', { name: 'Open original document' }).click();
  await expect(canvas).toBeVisible();
  expect(external).toEqual([]);
});

test('the knowledge canvas focuses two descendant levels and restores the full notebook', async ({
  app,
  page,
}, testInfo) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto(app.launchUrl);
  await page.getByRole('main').getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Branch behavior');
  await page.getByRole('button', { name: 'Save changes' }).click();
  const graph = page.getByRole('region', { name: 'Knowledge graph' });
  await expect(graph.getByRole('heading', { name: 'Branch behavior' })).toBeVisible();
  const notebookId = new URL(page.url()).hash.split('/')[2];
  const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf') ?? '');
  async function createTopic(name: string, parentId?: string) {
    const response = await page.request.post(
      `${app.origin}/api/v1/notebooks/${notebookId}/topics`,
      {
        headers: {
          Origin: app.origin,
          'X-CSRF-Token': csrf,
          'Idempotency-Key': crypto.randomUUID(),
        },
        data: { name, parentId, sourceIds: [], conceptIds: [] },
      },
    );
    expect(response.status()).toBe(201);
    const { id } = (await response.json()) as { id: string };
    return id;
  }
  const parent = await createTopic('Parent cluster');
  await createTopic('Outside cluster');
  const branch = await createTopic('Focused cluster', parent);
  await createTopic('Sibling cluster', parent);
  const child = await createTopic('First level', branch);
  const grandchild = await createTopic('Second level', child);
  await createTopic('Third level', grandchild);

  const node = (name: string) => graph.locator('.graph-node').getByText(name, { exact: true });
  const focused = graph.getByRole('button', { name: 'Focused cluster 1', exact: true });
  await expect(focused).toBeVisible();
  await focused.press('Enter');
  await expect(focused).toHaveAttribute('data-current', 'true');
  await expect(focused).toBeFocused();
  await expect(node('First level')).toBeVisible();
  await expect(node('Second level')).toBeVisible();
  await expect(graph.getByRole('button', { name: 'First level 1', exact: true })).toHaveAttribute(
    'data-distance',
    '1',
  );
  const distant = graph.getByRole('button', { name: 'Second level 1', exact: true });
  await expect(distant).toHaveAttribute('data-distance', '2');
  await expect(distant).toHaveCSS('filter', 'blur(0.8px)');
  await expect(distant).toHaveCSS('opacity', '0.62');
  for (const hidden of ['Parent cluster', 'Outside cluster', 'Sibling cluster', 'Third level'])
    await expect(node(hidden)).toHaveCount(0);
  await expect(graph.getByText('1 deeper node', { exact: true })).toBeVisible();
  const beam = graph.locator('.graph-beam').first();
  await expect(beam).toBeVisible();
  const start = await beam.evaluate((el) => getComputedStyle(el).strokeDashoffset);
  await expect
    .poll(() => beam.evaluate((el) => getComputedStyle(el).strokeDashoffset))
    .not.toBe(start);

  const showAll = graph.getByRole('button', { name: 'Show all nodes' });
  await showAll.click();
  await expect(node('Third level')).toBeVisible();
  await expect(node('Parent cluster')).toBeVisible();
  await graph.getByRole('button', { name: 'Sibling cluster', exact: true }).click();
  await expect(node('First level')).toBeVisible();
  await showAll.click();
  await expect(graph.getByRole('button', { name: 'Sibling cluster', exact: true })).toBeVisible();
  await expect(node('First level')).toHaveCount(0);
  await graph.getByRole('button', { name: 'Go to parent branch' }).click();
  await expect(
    graph.getByRole('button', { name: 'Parent cluster 2', exact: true }),
  ).toHaveAttribute('data-current', 'true');

  await graph.getByRole('link', { name: 'Overview' }).click();
  await graph.getByRole('button', { name: 'Switch to dark theme' }).click();
  await graph.getByRole('button', { name: 'Full screen', exact: true }).click();
  await expect(graph.getByRole('button', { name: 'Exit full screen' })).toBeVisible();
  await expect(page.locator('.graph-workspace:fullscreen')).toHaveAttribute(
    'data-graph-theme',
    'dark',
  );
  expect(await graph.evaluate((el) => el.clientWidth)).toBe(1440);
  const screenshot = testInfo.outputPath('fullscreen-dark.png');
  await page.screenshot({ path: screenshot });
  await testInfo.attach('fullscreen-dark', { path: screenshot });
  await graph.getByRole('button', { name: 'Exit full screen' }).click();
  await page.reload();
  await expect(graph.getByRole('button', { name: 'Switch to light theme' })).toBeVisible();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(graph.locator('.graph-beam-trail').first()).toBeHidden();
});

test('notebook file tree opens nested content and renders note tables in the hover preview', async ({
  app,
  page,
}, testInfo) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto(app.launchUrl);
  await page.getByRole('main').getByRole('button', { name: 'New notebook' }).first().click();
  await page.getByLabel('Name', { exact: true }).fill('Protocol notebook');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  const graph = page.getByRole('region', { name: 'Knowledge graph' });
  await expect(graph.getByRole('heading', { name: 'Protocol notebook' })).toBeVisible();
  const nodes = graph.getByRole('group', { name: 'Nodes and connections' });
  // The empty screen keeps its graph mounted behind the import surface.
  const viewport = graph.locator('[data-graph-viewport]');
  await expect(viewport).toHaveAttribute('transform', /^translate\(/);
  const initialTransform = (await viewport.getAttribute('transform')) ?? '';
  const notebookId = new URL(page.url()).hash.split('/')[2];
  const csrf = await page.evaluate(() => sessionStorage.getItem('chronoscribble-csrf') ?? '');
  async function create(path: string, data: object) {
    const response = await page.request.post(
      `${app.origin}/api/v1/notebooks/${notebookId}/${path}`,
      {
        headers: {
          Origin: app.origin,
          'X-CSRF-Token': csrf,
          'Idempotency-Key': crypto.randomUUID(),
        },
        data,
      },
    );
    expect(response.status()).toBe(201);
    return ((await response.json()) as { id: string }).id;
  }
  const note = await create('concepts', {
    names: { en: 'Protocol matrix' },
    contentStatus: 'mentioned_only',
    userNote: [
      '**Transport formats**',
      '',
      '- Read by protocol',
      '',
      '| Format | SOAP | REST | gRPC |',
      '| --- | --- | --- | --- |',
      '| Encoding | XML | JSON | Protobuf |',
    ].join('\n'),
  });
  const parent = await create('topics', { name: 'Protocols', sourceIds: [], conceptIds: [note] });
  await create('topics', {
    name: 'Reference notes',
    parentId: parent,
    sourceIds: [],
    conceptIds: [],
  });
  const node = nodes.getByRole('button', { name: 'Protocol matrix', exact: true });
  await expect(node).toBeVisible();
  await expect(viewport).not.toHaveAttribute('transform', initialTransform);

  await openNotebookContents(page);
  const contents = page.getByRole('navigation', { name: 'Notebook contents' });
  const folder = contents.getByRole('button', { name: 'Protocols', exact: true });
  await expect(folder).toHaveAttribute('aria-expanded', 'false');
  await expect(contents.getByRole('link', { name: 'Reference notes' })).toBeHidden();
  await folder.press('Enter');
  await expect(folder).toHaveAttribute('aria-expanded', 'true');
  await expect(contents.getByRole('link', { name: 'Reference notes' })).toBeVisible();
  const noteControl = contents.getByRole('button', { name: 'Protocol matrix' });
  await noteControl.click();
  await expect(contents.getByRole('table').getByRole('cell', { name: 'XML' })).toBeVisible();
  expect(
    await contents.evaluate((tree) => tree.scrollWidth - tree.clientWidth),
  ).toBeLessThanOrEqual(1);

  await node.hover();
  const preview = graph.getByRole('tooltip');
  await expect(preview.getByRole('listitem')).toHaveText('Read by protocol');
  await expect(preview.getByRole('columnheader', { name: 'SOAP' })).toBeVisible();
  await expect(preview.getByRole('cell', { name: 'Protobuf' })).toBeVisible();
  const screenshot = testInfo.outputPath('file-tree-with-markdown-preview.png');
  await page.screenshot({ path: screenshot });
  await testInfo.attach('file-tree-with-markdown-preview', { path: screenshot });
  await page.keyboard.press('Escape');
  await expect(preview).toBeHidden();

  await graph.getByRole('button', { name: 'Zoom out' }).click();
  const manualTransform = (await viewport.getAttribute('transform')) ?? '';
  await create('topics', { name: 'Additional topic', sourceIds: [], conceptIds: [] });
  await expect(nodes.getByRole('button', { name: 'Additional topic', exact: true })).toBeAttached();
  await expect(viewport).toHaveAttribute('transform', manualTransform);

  await graph.getByRole('button', { name: 'Switch to dark theme' }).click();
  await expect(contents).toBeVisible();
  const treeScan = await new AxeBuilder({ page }).include('.file-tree').analyze();
  expect(treeScan.violations.map((violation) => violation.id)).toEqual([]);
  await noteControl.click();
  await expect(contents.getByRole('table')).toBeHidden();
  await contents.getByRole('link', { name: 'Open note Protocol matrix' }).click();
  await expect(page).toHaveURL(new RegExp(`/c/${note}$`));
});

test('analysis publishes draft concepts with source evidence and tracks automatic PDF import', async ({
  app,
  page,
}) => {
  const badRoutes: string[] = [];
  page.on('response', (response) => {
    if (response.url().startsWith(app.origin + '/api/v1/') && response.status() >= 400)
      badRoutes.push(new URL(response.url()).pathname);
  });
  await page.goto(app.launchUrl);
  await setUiLanguage(page, 'vi');
  await expect(page.getByRole('heading', { name: 'Sổ kiến thức', exact: true })).toBeVisible();
  const model = await configureFixtureModel(page, app.origin);
  const sourceText = ['# Kiến thức 📚', '', '## Giao thức', '', model.paragraph].join('\n');
  try {
    await page
      .getByRole('main')
      .getByRole('button', { name: 'Tạo sổ mới', exact: true })
      .first()
      .click();
    await page.getByLabel('Tên', { exact: true }).fill('Worker E2E');
    await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Worker E2E', exact: true })).toBeVisible();
    await page
      .getByRole('main')
      .getByRole('button', { name: 'Thêm tài liệu', exact: true })
      .first()
      .click();
    await page.locator('input[type=file]').setInputFiles({
      name: 'Extraction fixture.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from(sourceText),
    });
    await page.getByRole('button', { name: 'Mở tài liệu', exact: true }).click();
    await expect(page.getByRole('dialog')).not.toBeVisible();
    const panel = page.getByRole('region', { name: 'Phân tích tài liệu' });
    const outline = page.getByRole('navigation', { name: 'Mục lục tài liệu' });
    const section = outline.locator('ol > li > ol > li').filter({ hasText: 'Giao thức' });
    await expect(section.getByRole('link', { name: 'Giao thức', exact: true })).toBeVisible();
    await expect(outline.getByRole('link', { name: 'MQTT', exact: true })).toHaveCount(0);
    await expect(panel.getByRole('status')).toContainText('Model đã xác minh. Bật phân tích');
    expect(model.requests).toEqual([]);
    await panel.getByRole('link', { name: 'Mở cài đặt phân tích', exact: true }).click();
    await expect(
      page.getByRole('heading', { name: 'Phân tích tài liệu', exact: true }),
    ).toBeFocused();
    const automatic = page.getByRole('checkbox', { name: 'Tự động phân tích tài liệu mới' });
    await expect(automatic).toBeChecked();
    await expect(page.locator('#model-analysis-notice')).toContainText('Jev');
    model.failNextJevProbe();
    await page.getByRole('button', { name: 'Kiểm tra và bật phân tích', exact: true }).click();
    await expect(page.getByText(/Jev gặp lỗi.*Phân tích đang tắt/)).toBeVisible();
    await expect(page.getByText('Đã bật phân tích tài liệu.', { exact: true })).toHaveCount(0);
    expect(model.requests).toEqual([]);
    await page.getByRole('button', { name: 'Kiểm tra và bật phân tích', exact: true }).click();
    await expect(page.getByText('Đã bật phân tích tài liệu.', { exact: true })).toBeVisible();
    await expect(page.locator('#model-analysis-notice')).toHaveCount(0);
    await expect(page.locator('summary').filter({ hasText: 'Token LLM' })).toHaveText(
      'Token LLM · 45',
    );
    await expect(page.locator('summary').filter({ hasText: 'Token Jev' })).toHaveText(
      'Token Jev · không có số liệu',
    );
    await page.getByRole('link', { name: 'Quay lại tài liệu', exact: true }).click();
    await expect(panel.getByRole('status')).toContainText('Sẵn sàng phân tích');
    const breakdown = panel.locator('details').filter({ hasText: 'Token đầu vào theo bước' });
    await breakdown.locator('summary').click();
    await expect(breakdown).toContainText('Phân loại nội dung · Jev');
    await expect(breakdown).toContainText('Viết ghi chú · LLM');
    await breakdown.locator('summary').click();
    expect(model.requests).toEqual([]);
    const resumeFirst = model.pauseExtraction();
    try {
      await panel.getByRole('button', { name: 'Phân tích', exact: true }).click();
      await expect(panel.getByRole('status')).toContainText('Đang viết ghi chú');
    } finally {
      resumeFirst();
    }
    await expect(panel.getByRole('button', { name: 'Phân tích lại', exact: true })).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      390,
    );
    const scan = await new AxeBuilder({ page }).include('.source-analysis').analyze();
    expect(scan.violations.map((violation) => violation.id)).toEqual([]);
    const reviewed = section.getByRole('link', { name: 'MQTT', exact: true });
    await expect(reviewed).toHaveCount(1);
    const outlineScan = await new AxeBuilder({ page }).include('.document-outline').analyze();
    expect(outlineScan.violations.map((violation) => violation.id)).toEqual([]);
    await reviewed.click();
    const citedReader = page.getByRole('textbox', { name: 'Extraction fixture.md', exact: true });
    await expect
      .poll(() =>
        citedReader.evaluate((textarea: HTMLTextAreaElement) =>
          textarea.value.slice(textarea.selectionStart, textarea.selectionEnd),
        ),
      )
      .toBe(model.paragraph);
    await citedReader.evaluate((textarea: HTMLTextAreaElement) => textarea.setSelectionRange(0, 0));
    await reviewed.click();
    await expect
      .poll(() =>
        citedReader.evaluate((textarea: HTMLTextAreaElement) =>
          textarea.value.slice(textarea.selectionStart, textarea.selectionEnd),
        ),
      )
      .toBe(model.paragraph);
    expect(model.requests).toEqual([model.paragraph]);
    const originalDocumentUrl = page.url().split('?')[0];
    const notebookUrl = page.url().split('/s/')[0];
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(notebookUrl);
    await openNotebookContents(page);
    const contents = page.getByRole('navigation', { name: 'Nội dung sổ' });
    const notes = contents.getByRole('group', { name: 'Mục đọc', exact: true });
    const documents = contents.getByRole('group', { name: 'Tài liệu chưa phân loại', exact: true });
    await expect(documents.getByRole('link', { name: /Extraction fixture\.md/ })).toBeVisible();
    await expect(notes.getByRole('link', { name: /Extraction fixture\.md/ })).toHaveCount(0);
    await expect(documents.getByRole('button', { name: 'Giao thức', exact: true })).toHaveCount(0);
    await expect(notes.getByRole('button', { name: 'Giao thức', exact: true })).toHaveCount(0);
    await expect(notes.getByRole('button', { name: 'MQTT', exact: true })).toBeVisible();
    await page.goto(`${app.origin}/#/settings?section=access`);
    await expect(page.locator('summary').filter({ hasText: 'Token LLM' })).toHaveText(
      'Token LLM · 60',
    );
    await expect(automatic).toBeChecked();
    await automatic.click();
    await expect(automatic).not.toBeChecked();
    await automatic.click();
    await expect(automatic).toBeChecked();
    await page.reload();
    await expect(automatic).toBeChecked();
    await page.goto(notebookUrl);
    const resume = model.pauseExtraction();
    await page
      .getByRole('main')
      .getByRole('button', { name: 'Thêm tài liệu', exact: true })
      .first()
      .click();
    await page.locator('input[type=file]').setInputFiles('tests/fixtures/selectable-text.pdf');
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByText('Đã nhập', { exact: true })).toBeVisible();
    await dialog.getByRole('button', { name: 'Close', exact: true }).click();
    const summaryLink = page
      .getByRole('article')
      .getByRole('link', { name: /selectable-text\.pdf/ });
    await expect(summaryLink.getByRole('status')).toHaveText(
      /Đang (phân nhóm các ý|viết ghi chú) · 0\/1/,
    );
    await summaryLink.click();
    const progress = panel.getByRole('progressbar', { name: 'Tiến trình phân tích' });
    await expect(progress).toBeVisible();
    await expect(progress).toHaveAttribute('aria-valuenow', '0');
    await expect(panel.getByRole('status')).toContainText('0/1 ghi chú đã kiểm tra');
    await page.goto(`${notebookUrl}/documents`);
    const sourceRow = page.getByRole('link', { name: /selectable-text\.pdf/ });
    await expect(sourceRow.getByRole('status')).toHaveText(
      /Đang (phân nhóm các ý|viết ghi chú) · 0\/1/,
    );
    resume();
    await expect(sourceRow.getByRole('status')).toHaveText('Đã phân tích');
    await sourceRow.click();
    await expect(panel.getByRole('button', { name: 'Phân tích lại', exact: true })).toBeVisible();
    expect(model.requests).toHaveLength(2);
    expect(badRoutes).toEqual([]);

    await page.goto(originalDocumentUrl);
    await expect(panel.getByRole('checkbox')).toHaveCount(0);
    await expect(panel.getByText('Jev đang bật.', { exact: false })).toBeVisible();
    const savedConfirm = page.waitForEvent('dialog').then((dialog) => dialog.accept());
    await panel.getByRole('button', { name: 'Phân tích lại', exact: true }).click();
    await savedConfirm;
    await expect(panel.getByRole('button', { name: 'Phân tích lại', exact: true })).toBeVisible();
    await outline.getByRole('link', { name: 'MQTT', exact: true }).click();
    await expect
      .poll(() =>
        citedReader.evaluate((textarea: HTMLTextAreaElement) =>
          textarea.value.slice(textarea.selectionStart, textarea.selectionEnd),
        ),
      )
      .toBe(model.paragraph);
    expect(model.requests).toHaveLength(3);
    expect(badRoutes).toEqual([]);
  } finally {
    await model.close();
  }
});

test('the production UI uses the loopback listener and keeps workspace files private', async ({
  app,
  page,
}) => {
  await page.goto(app.launchUrl);
  await expect(page.getByRole('heading', { name: 'Notebooks', exact: true })).toBeVisible();
  expect(new URL(page.url()).origin).toBe(app.origin);
  const html = await page.request.get(app.origin);
  expect(html.headers()['cache-control']).toBe('no-cache');
  const privatePath = join(app.root, 'workspace.sqlite').replaceAll('\\', '/');
  const denied = await page.request.get(`${app.origin}/@fs/${privatePath}`);
  expect(denied.status()).toBe(404);
  expect(await denied.text()).not.toContain('SQLite format');
});

test('a stale entry reloads once and opens Settings after a chunk is replaced', async ({
  app,
  page,
}) => {
  const oldEntry = '/assets/previous-entry.js';
  const oldSettings = 'SettingsPage-previous.js';
  let currentEntry = '';
  await page.route(`${app.origin}${oldEntry}`, async (route) => {
    const response = await route.fetch({ url: `${app.origin}${currentEntry}` });
    const bundle = await response.text();
    await route.fulfill({
      response,
      body: bundle.replaceAll(/SettingsPage-[\w-]+\.js/g, oldSettings),
    });
  });
  await page.route(`${app.origin}/assets/${oldSettings}`, (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.route(
    (url) => url.origin === app.origin && url.pathname === '/',
    async (route) => {
      const response = await route.fetch();
      const html = await response.text();
      const entry = html.match(/<script type="module"[^>]*src="([^"]+)"/)?.[1];
      expect(entry).toBeTruthy();
      currentEntry = entry!;
      await route.fulfill({ response, body: html.replace(currentEntry, oldEntry) });
    },
    { times: 1 },
  );
  await page.goto(app.launchUrl);
  await expect(page.getByRole('heading', { name: 'Notebooks', exact: true })).toBeVisible();
  await expect(page.locator('script[type="module"][src]')).toHaveAttribute('src', oldEntry);
  await page.getByRole('navigation').getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await expect(page.locator('script[type="module"][src]')).toHaveAttribute('src', currentEntry);
  await expect(page).toHaveURL(/#\/settings$/);
});

test('a missing Settings chunk on the current build offers a manual reload', async ({
  app,
  page,
}) => {
  await page.goto(app.launchUrl);
  await expect(page.getByRole('heading', { name: 'Notebooks', exact: true })).toBeVisible();
  const settingsChunk = '**/assets/SettingsPage-*.js';
  await page.route(settingsChunk, (route) => route.fulfill({ status: 404 }));
  await page.getByRole('navigation').getByRole('link', { name: 'Settings', exact: true }).click();
  const reload = page.getByRole('button', { name: 'Reload page', exact: true });
  await expect(reload).toBeVisible();
  await page.unroute(settingsChunk);
  await reload.click();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
});

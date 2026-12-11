import type { Page } from '@playwright/test';

export async function setUiLanguage(page: Page, lang: 'vi' | 'en') {
  const previous = await page.evaluate(() => location.hash);
  await page.evaluate(() => (location.hash = '/settings?section=preferences'));
  const changed = page.waitForResponse(
    (response) =>
      response.url().endsWith('/settings/preferences') && response.request().method() === 'PATCH',
  );
  await page
    .getByRole('combobox', { name: /Ngôn ngữ giao diện|Interface language/i })
    .selectOption(lang);
  await changed;
  await page.evaluate((hash) => (location.hash = hash), previous);
}

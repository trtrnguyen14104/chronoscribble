import { copyFileSync, mkdirSync } from 'node:fs';

const directory = new URL('../dist/renderer/fonts/', import.meta.url);
mkdirSync(directory, { recursive: true });

for (const subset of ['latin', 'latin-ext', 'vietnamese']) {
  copyFileSync(
    new URL(
      import.meta.resolve(
        `@fontsource/be-vietnam-pro/files/be-vietnam-pro-${subset}-400-normal.woff2`,
      ),
    ),
    new URL(`${subset}-400.woff2`, directory),
  );
}

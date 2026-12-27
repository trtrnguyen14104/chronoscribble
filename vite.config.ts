import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { prepareIcons } from './tools/icon-catalog.ts';

export default defineConfig({
  root: 'apps/web',
  define: { __ICON_CATALOG__: JSON.stringify(prepareIcons()) },
  plugins: [react()],
  build: {
    outDir: '../../dist/web',
    emptyOutDir: true,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [{ name: 'react', test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ }],
        },
      },
    },
  },
});

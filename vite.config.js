import {defineConfig} from 'vite';

// React preview of the Astryx UI. The Flask app (app.py) is unaffected.
export default defineConfig({
  root: 'web',
  oxc: {jsx: {runtime: 'automatic'}},
  build: {outDir: '../dist', emptyOutDir: true},
});

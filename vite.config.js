import {defineConfig} from 'vite';

// React UI (web/) for the SmartWing app. Data comes from the Flask app (app.py),
// which must be running: Vite forwards /api to it. Every other path, such as
// /test/<id>, is served the React app, which picks the page by path.
const FLASK = process.env.FLASK_URL ?? 'http://127.0.0.1:5000';
const toFlask = {'/api': FLASK};

export default defineConfig({
  root: 'web',
  oxc: {jsx: {runtime: 'automatic'}},
  server: {proxy: toFlask},
  preview: {proxy: toFlask},
  build: {outDir: '../dist', emptyOutDir: true},
});

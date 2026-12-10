import {defineConfig} from 'vite';

// React UI (web/) for the SmartWing app. Data comes from the Flask app (app.py),
// which must be running: in development Vite forwards its API and the
// server-rendered pages it links to (test detail, static files) to Flask.
const FLASK = process.env.FLASK_URL ?? 'http://127.0.0.1:5000';
const toFlask = {'/api': FLASK, '/test': FLASK, '/static': FLASK, '/sync': FLASK};

export default defineConfig({
  root: 'web',
  oxc: {jsx: {runtime: 'automatic'}},
  server: {proxy: toFlask},
  preview: {proxy: toFlask},
  build: {outDir: '../dist', emptyOutDir: true},
});

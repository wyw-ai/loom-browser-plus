'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const catalog = JSON.parse(fs.readFileSync(path.join(root, 'catalog.json'), 'utf8'));
const registry = JSON.parse(fs.readFileSync(path.join(root, 'registry.json'), 'utf8'));
const app = fs.readFileSync(path.join(root, 'app.yaml'), 'utf8');
const manifest = app.slice(0, app.indexOf('\nexports:'));

test('catalog publishes one isolated browser-plus package', () => {
  assert.equal(catalog.id, 'browser-plus-source');
  assert.equal(catalog.items.length, 1);
  const [item] = catalog.items;
  assert.equal(item.id, 'browser-plus');
  assert.equal(item.kind, 'app');
  assert.deepEqual(item.platforms, ['linux']);
  assert.deepEqual(item.source, {
    package_kind: 'app',
    application: 'browser-plus',
    repository: 'https://github.com/wyw-ai/loom-browser-plus',
  });
});

test('registry recipe matches the catalog package', () => {
  assert.deepEqual(registry.repositories, [
    {
      repository: 'https://github.com/wyw-ai/loom-browser-plus',
      packages: ['app/browser-plus'],
    },
  ]);
  assert.match(app, /^app: \{code: browser-plus,/m);
  const actions = [...manifest.matchAll(/^  ([a-z_]+):$/gm)].map((match) => match[1]);
  const exports = [...app.matchAll(/^  - ([a-z_]+)$/gm)].map((match) => match[1]);
  assert.equal(actions.length, 21);
  assert.deepEqual(exports.sort(), actions.sort());
  assert.ok(actions.includes('create_handoff'));
  assert.ok(actions.includes('claim_handoff'));
  assert.ok(actions.includes('end_handoff'));
});

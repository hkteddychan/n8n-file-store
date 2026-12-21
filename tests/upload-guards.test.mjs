// Regression tests for upload.html client-side guards (audit PR2).
// Run: node --test tests/upload-guards.test.mjs
// These tests stub the DOM/XHR and exercise the inline script's real
// event handlers. They never contact the n8n webhook.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('../upload.html', import.meta.url), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const MB = 1024 * 1024;

function loadPage() {
  const elements = {};
  const makeEl = (id) => ({
    id,
    style: {},
    textContent: '',
    innerHTML: '',
    value: '',
    disabled: id === 'uploadBtn',
    handlers: {},
    classList: { add() {}, remove() {} },
    addEventListener(type, fn) { this.handlers[type] = fn; },
    click() {},
    querySelector: () => ({ href: 'https://example.invalid/file' }),
  });
  const xhrs = [];
  class FakeXHR {
    constructor() { this.upload = {}; this.timeout = 0; xhrs.push(this); }
    open(method, url) { this.method = method; this.url = url; }
    send(body) { this.body = body; this.sent = true; }
  }
  class FakeFormData {
    constructor() { this.entries = []; }
    append(k, v) { this.entries.push([k, v]); }
  }
  const sandbox = {
    document: {
      getElementById(id) { return (elements[id] ??= makeEl(id)); },
    },
    XMLHttpRequest: FakeXHR,
    FormData: FakeFormData,
    navigator: { clipboard: { writeText: async () => {} } },
    console,
    setTimeout,
  };
  vm.createContext(sandbox);
  vm.runInContext(script, sandbox);
  // Touch every element the script looks up so assertions can read them.
  for (const id of ['dropZone', 'fileInput', 'uploadBtn', 'fileInfo',
    'progress', 'progressFill', 'status', 'error', 'result',
    'downloadLink', 'copyBtn']) sandbox.document.getElementById(id);

  const select = (files) =>
    elements.fileInput.handlers.change({ target: { files } });
  const drop = (files) =>
    elements.dropZone.handlers.drop({
      preventDefault() {}, dataTransfer: { files },
    });
  const clickUpload = async () => {
    await elements.uploadBtn.handlers.click();
  };
  return { elements, xhrs, select, drop, clickUpload };
}

const validFile = (over = {}) =>
  ({ name: 'photo.png', size: 1024, type: 'image/png', ...over });

test('UI states the real 100MB cap, not 2GB, and that the server must re-validate', () => {
  assert.match(html, /100\s*MB/);
  assert.doesNotMatch(html, /2GB/);
  assert.match(html, /伺服器端必須再驗證/);
});

test('file over 100MB is rejected before upload and button stays disabled', () => {
  const { elements, select } = loadPage();
  select([validFile({ size: 100 * MB + 1 })]);
  assert.equal(elements.uploadBtn.disabled, true);
  assert.equal(elements.error.style.display, 'block');
  assert.match(elements.error.textContent, /100\s*MB/);
});

test('file at exactly 100MB is accepted (GitHub blocks only above 100MB)', () => {
  const { elements, select } = loadPage();
  select([validFile({ size: 100 * MB })]);
  assert.equal(elements.uploadBtn.disabled, false);
});

test('empty file is rejected', () => {
  const { elements, select } = loadPage();
  select([validFile({ size: 0 })]);
  assert.equal(elements.uploadBtn.disabled, true);
  assert.match(elements.error.textContent, /空/);
});

test('executable / active-content types are rejected', () => {
  for (const f of [
    validFile({ name: 'evil.exe', type: 'application/octet-stream' }),
    validFile({ name: 'page.html', type: 'text/html' }),
    validFile({ name: 'pic.svg', type: 'image/svg+xml' }),
    validFile({ name: 'script.js', type: 'text/javascript' }),
    validFile({ name: 'noext', type: '' }),
  ]) {
    const { elements, select } = loadPage();
    select([f]);
    assert.equal(elements.uploadBtn.disabled, true, f.name);
    assert.equal(elements.error.style.display, 'block', f.name);
    assert.match(elements.error.textContent, /類型/, f.name);
  }
});

test('extension/MIME mismatch is rejected', () => {
  const { elements, select } = loadPage();
  select([validFile({ name: 'photo.png', type: 'text/html' })]);
  assert.equal(elements.uploadBtn.disabled, true);
  assert.match(elements.error.textContent, /類型/);
});

test('common document/archive/media types are accepted', () => {
  for (const f of [
    validFile({ name: 'a.pdf', type: 'application/pdf' }),
    validFile({ name: 'a.zip', type: 'application/zip' }),
    validFile({ name: 'a.txt', type: 'text/plain' }),
    validFile({ name: 'a.mp4', type: 'video/mp4' }),
    validFile({ name: 'a.docx', type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }),
  ]) {
    const { elements, select } = loadPage();
    select([f]);
    assert.equal(elements.uploadBtn.disabled, false, f.name);
  }
});

test('selecting an invalid file after a valid one clears the selection', async () => {
  const { elements, select, clickUpload, xhrs } = loadPage();
  select([validFile()]);
  assert.equal(elements.uploadBtn.disabled, false);
  select([validFile({ name: 'evil.exe', type: 'application/octet-stream' })]);
  assert.equal(elements.uploadBtn.disabled, true);
  await clickUpload();
  assert.equal(xhrs.length, 0, 'must not upload the previously selected file');
});

test('multi-file selection warns that only the first file will be uploaded', () => {
  const { elements, select } = loadPage();
  select([validFile(), validFile({ name: 'second.png' })]);
  assert.match(elements.fileInfo.textContent, /只會上傳第一個/);
  assert.match(elements.fileInfo.textContent, /photo\.png/);
  assert.equal(elements.uploadBtn.disabled, false);
});

test('multi-file drop warns that only the first file will be uploaded', () => {
  const { elements, drop } = loadPage();
  drop([validFile(), validFile({ name: 'second.png' }), validFile({ name: 'third.png' })]);
  assert.match(elements.fileInfo.textContent, /3 個檔案/);
  assert.match(elements.fileInfo.textContent, /只會上傳第一個/);
});

test('upload re-validates: file grown past the cap after selection is not sent', async () => {
  const { elements, select, clickUpload, xhrs } = loadPage();
  const f = validFile();
  select([f]);
  f.size = 200 * MB;
  await clickUpload();
  assert.equal(xhrs.length, 0);
  assert.equal(elements.error.style.display, 'block');
});

async function startUpload() {
  const page = loadPage();
  page.select([validFile()]);
  await page.clickUpload();
  assert.equal(page.xhrs.length, 1);
  return { ...page, xhr: page.xhrs[0] };
}

test('XHR has a timeout and an ontimeout handler that restores the button', async () => {
  const { elements, xhr } = await startUpload();
  assert.ok(xhr.timeout > 0, 'xhr.timeout must be set');
  assert.equal(typeof xhr.ontimeout, 'function');
  xhr.ontimeout();
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.error.style.display, 'block');
  assert.match(elements.error.textContent, /逾時|超時|timeout/i);
});

test('HTTP error status shows an error and restores the button (no throw)', async () => {
  const { elements, xhr } = await startUpload();
  xhr.status = 500;
  xhr.statusText = 'Internal Server Error';
  xhr.responseText = 'oops';
  assert.doesNotThrow(() => xhr.onload());
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.error.style.display, 'block');
  assert.match(elements.error.textContent, /500/);
});

test('non-JSON 200 response does not leave the UI stuck on uploading', async () => {
  const { elements, xhr } = await startUpload();
  xhr.status = 200;
  xhr.responseText = '<html>not json</html>';
  assert.doesNotThrow(() => xhr.onload());
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.error.style.display, 'block');
  assert.notEqual(elements.status.textContent, '上傳中...');
});

test('JSON response without download_url is an error, button restored', async () => {
  const { elements, xhr } = await startUpload();
  xhr.status = 200;
  xhr.responseText = JSON.stringify({ ok: true });
  assert.doesNotThrow(() => xhr.onload());
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.error.style.display, 'block');
});

test('network error restores the button and hides progress', async () => {
  const { elements, xhr } = await startUpload();
  assert.equal(typeof xhr.onerror, 'function');
  xhr.onerror();
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.error.style.display, 'block');
  assert.equal(elements.progress.style.display, 'none');
});

test('successful upload still shows the result and restores the button', async () => {
  const { elements, xhr } = await startUpload();
  xhr.status = 200;
  xhr.responseText = JSON.stringify({ download_url: 'https://example.invalid/f.png' });
  xhr.onload();
  assert.equal(elements.result.style.display, 'block');
  assert.equal(elements.uploadBtn.disabled, false);
  assert.equal(elements.status.textContent, '上傳完成!');
});

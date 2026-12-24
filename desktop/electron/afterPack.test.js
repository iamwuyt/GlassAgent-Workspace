const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { brand, pristineExe } = require('./afterPack');

const desktop = path.join(__dirname, '..');

test('chỉ dùng electron.exe gốc khi đúng bản đang đóng gói', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'glass-pack-'));
  const dist = path.join(root, 'node_modules', 'electron', 'dist');
  assert.equal(pristineExe(root, '32.3.3'), null);
  fs.mkdirSync(dist, { recursive: true });
  fs.writeFileSync(path.join(dist, 'electron.exe'), 'MZ');
  fs.writeFileSync(path.join(dist, 'version'), '32.3.3');
  assert.equal(pristineExe(root, '32.3.3'), path.join(dist, 'electron.exe'));
  assert.equal(pristineExe(root, '33.0.0'), null);
});

test('hai lần gắn icon cho ra hai tệp .exe giống hệt nhau', { skip: process.platform !== 'win32' }, async () => {
  const { version, devDependencies } = require('../package.json');
  const source = pristineExe(desktop, devDependencies.electron);
  assert.ok(source, 'thiếu electron.exe trong node_modules');
  const rcedit = require('rcedit');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'glass-brand-'));
  const hashes = [];
  for (const name of ['a.exe', 'b.exe']) {
    const file = path.join(dir, name);
    fs.copyFileSync(source, file);
    await rcedit(file, brand(version, path.join(__dirname, 'icon.ico'), 'GlassAgent.exe'));
    hashes.push(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'));
    await new Promise((r) => setTimeout(r, 2100)); // qua mốc giây, để lộ dấu thời gian nếu có
  }
  assert.equal(hashes[0], hashes[1]);
});

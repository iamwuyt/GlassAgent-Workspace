import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { guideFor, linkTarget } from '../src/lumi/guide.mjs';
import { PARENT, SETTINGS_LIST, TITLES } from '../src/lumi/settings/pages.mjs';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const raw = read('../src/lumi/guide.json');
const guide = guideFor(JSON.parse(raw));
const tabs = SETTINGS_LIST.flat();

test('đủ 8 chuyên mục, mục nào cũng có nội dung và nút đi tắt', () => {
  assert.deepEqual(guide.map((s) => s.id), ['lumi', 'quick', 'call', 'skills', 'safety', 'lan', 'tips', 'fix']);
  for (const s of guide) {
    assert.ok(s.links.length, s.id);
    assert.equal(new Set(s.blocks.map((b) => b.title)).size, s.blocks.length, s.id);
    for (const b of s.blocks) assert.ok(b.text || b.rows?.length || b.say?.length, `${s.id}: ${b.title}`);
  }
});

test('trang nào của Cài đặt cũng có tên và tới được từ danh sách', () => {
  assert.equal(new Set(tabs).size, tabs.length);
  assert.deepEqual([...tabs, ...Object.keys(PARENT)].sort(), Object.keys(TITLES).sort());
  for (const up of Object.values(PARENT)) assert.ok(tabs.includes(up), up);
});

test('mọi nút đi tắt trỏ tới một trang Cài đặt có thật', () => {
  assert.ok(tabs.length > 10);
  for (const s of guide) for (const l of s.links) assert.ok(tabs.includes(linkTarget(l.to).tab), `${s.id}: ${l.to}`);
  const to = (id) => guide.find((s) => s.id === id).links.map((l) => l.to);
  assert.deepEqual([to('lan'), to('lumi'), to('quick'), to('safety')], [['mobile'], ['appearance', 'sound'], ['safety', 'memories'], ['safety']]);
  assert.deepEqual(linkTarget('sound'), { tab: 'appearance', sounds: true });
});

test('không có dấu &, biểu tượng cảm xúc hay gạch ngang dài', () => {
  assert.doesNotMatch(raw, /[&—–]|\p{Extended_Pictographic}/u);
});

test('chỉ hiện phần dành cho PC, vẫn có mẹo cho cả ba hệ điều hành', () => {
  const text = JSON.stringify(guide);
  assert.ok(text.includes('Ctrl + Alt + K') && !text.includes('Giữ phím giảm âm lượng 2 giây'));
  assert.deepEqual(guide.find((s) => s.id === 'tips').blocks.map((b) => b.title), ['Windows 11', 'Android 16', 'iOS 27']);
});

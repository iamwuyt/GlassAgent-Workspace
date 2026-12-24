import test from 'node:test';
import assert from 'node:assert/strict';
import { comboOf, showCombo } from '../src/lumi/hotkey.mjs';

test('Đọc tổ hợp phím vừa bấm', () => {
  assert.equal(comboOf({ key: ' ', code: 'Space', altKey: true }), 'Alt+Space');
  assert.equal(comboOf({ key: 'đ', code: 'KeyD', ctrlKey: true, altKey: true }), 'Ctrl+Alt+D');
  assert.equal(comboOf({ key: '!', code: 'Digit1', ctrlKey: true, shiftKey: true }), 'Ctrl+Shift+1');
  assert.equal(comboOf({ key: 'F9', code: 'F9', metaKey: true }), 'Win+F9');
  assert.equal(comboOf({ key: 'Alt', code: 'AltLeft', altKey: true }), '');
  assert.equal(showCombo('Ctrl+Alt+Space'), 'Ctrl + Alt + Phím cách');
});

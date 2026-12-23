const test = require('node:test');
const assert = require('node:assert/strict');
const { snap, resize } = require('./pill');

const AREA = { x: 0, y: 0, width: 1920, height: 1040 };

test('ORB thả ở đâu cũng về mép gần nhất, không ra ngoài màn hình', () => {
  assert.deepEqual(snap({ x: 700, y: 300, width: 136, height: 150 }, AREA), { x: 10, y: 300, width: 136, height: 150 });
  assert.equal(snap({ x: 1200, y: 300, width: 136, height: 150 }, AREA).x, 1920 - 136 - 10);
  assert.equal(snap({ x: 1900, y: 1030, width: 136, height: 150 }, AREA).y, 1040 - 150 - 10);
});

test('Thẻ đầy đủ chỉ hút khi đã ở sát mép', () => {
  assert.equal(snap({ x: 30, y: 100, width: 312, height: 400 }, AREA).x, 10);
  assert.equal(snap({ x: 500, y: 100, width: 312, height: 400 }, AREA).x, 500);
});

test('Mở thẻ từ ORB: mép đang tựa đứng yên', () => {
  assert.equal(resize({ x: 10, y: 100, width: 136, height: 150 }, 312, 400, AREA).x, 10);
  const right = resize({ x: 1774, y: 100, width: 136, height: 150 }, 312, 400, AREA);
  assert.equal(right.x + right.width, 1910);
  assert.equal(resize({ x: 10, y: 880, width: 136, height: 150 }, 312, 400, AREA).y, 1040 - 400 - 10);
});

test('Màn hình phụ nằm bên trái màn hình chính (tọa độ âm)', () => {
  const left = { x: -1280, y: 0, width: 1280, height: 1000 };
  assert.equal(snap({ x: -1000, y: 50, width: 136, height: 150 }, left).x, -1270);
});

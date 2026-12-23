/**
 * Cảnh các Lumi gặp nhau khi ghép máy, lấy từ maket, theo khung 960 x 540. `e` là số giây từ lúc bắt đầu.
 * Hai máy: nhảy lại gần nhau, nối LAN rồi cùng cười. Ba máy trở lên: chạy vòng tròn quanh nhãn ở giữa.
 * Bản Android (LanScene.kt) và iPhone (LanScene.swift) dùng cùng công thức; sửa một nơi thì sửa cả ba.
 */
const { PI, sin, cos, abs, min, max } = Math;
export const LAN_W = 960;
export const LAN_H = 540;
/** Các nét mặt dùng trong cảnh: 0 nhìn trái, 1 nhìn phải, 3 cười. */
const LEFT = 0;
const RIGHT = 1;
const SMILE = 3;
const BASE_Y = 278;

const lumi = (x, y, size, face, rest) => ({ x, y, size, face, rot: 0, sx: 1, sy: 1, labelY: y + size * 0.62, ...rest });

function pair(e) {
  const near = min(1, e / 2);
  const ease = near < 0.5 ? 2 * near * near : 1 - (-2 * near + 2) ** 2 / 2;
  const step = 157 * ease;
  const smiling = e >= 3.1;
  let y = BASE_Y;
  let rot = 0;
  let stretch = 0;
  if (e < 2) {
    const hop = e % 1;
    const arc = sin(PI * hop) ** 1.35;
    y -= 66 * arc;
    rot = arc * 0.08;
    stretch = sin(PI * 2 * hop) * 0.06;
  } else if (smiling) {
    const joy = (e - 3.1) * 3.4;
    y -= abs(sin(joy)) * 12 * min(1, (e - 3.1) / 0.4);
    rot = 0.06 * sin(joy);
  } else {
    y -= sin((e - 2) * 5) * 3;
  }
  const shape = { sx: 1 - stretch, sy: 1 + stretch, labelY: BASE_Y + 114 };
  return {
    lumis: [
      lumi(185 + step, y, 168, smiling ? SMILE : RIGHT, { ...shape, rot }),
      lumi(775 - step, y, 168, smiling ? SMILE : LEFT, { ...shape, rot: -rot }),
    ],
    beam: max(0, min(1, (e - 2) / 0.85)),
    beamY: y,
    linked: smiling,
  };
}

function circle(count, e) {
  const lumis = [];
  const k = count > 3 ? 3 / count + 0.12 : 1;
  for (let i = 0; i < count; i += 1) {
    const a = e * 1.35 + (i * PI * 2) / count;
    const size = 148 * k * (0.88 + 0.16 * ((sin(a) + 1) / 2));
    const y = LAN_H / 2 + sin(a) * 132 - abs(sin(e * 6.4 + i * 2.1) * 8);
    lumis.push(lumi(LAN_W / 2 + cos(a) * 205, y, size, SMILE, { rot: cos(a) * 0.08, labelY: y + size * 0.6 }));
  }
  return { lumis, beam: 0, beamY: LAN_H / 2, linked: true };
}

/** `count` là số máy tính cả máy này, tối đa 5 để các Lumi không chồng lên nhau. */
export const lanScene = (count, e) => (count <= 2 ? pair(e) : circle(min(5, count), e));

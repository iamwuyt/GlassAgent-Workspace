// Vị trí cửa sổ Mini-Bar: hút vào mép màn hình và giữ yên mép đang tựa khi đổi cỡ. Hàm thuần để kiểm thử được.
const EDGE = 10;
const CARD_PULL = 44;
/** Hẹp hơn mức này là ORB (chỉ còn vòng Lumi). */
const ORB_MAX = 170;

const clamp = (v, lo, hi) => Math.max(lo, Math.min(Math.max(lo, hi), v));

/** Giữ cửa sổ nằm trọn trong vùng làm việc. */
function fit(b, area) {
  return {
    ...b,
    x: Math.round(clamp(b.x, area.x + EDGE, area.x + area.width - b.width - EDGE)),
    y: Math.round(clamp(b.y, area.y + EDGE, area.y + area.height - b.height - EDGE)),
  };
}

/** Đang tựa mép trái hay phải: tính theo tâm cửa sổ. */
const onLeft = (b, area) => b.x + b.width / 2 < area.x + area.width / 2;

/** Thả tay sau khi kéo: ORB luôn về mép gần nhất, thẻ chỉ hút khi đã ở sát mép. */
function snap(b, area) {
  const left = area.x + EDGE;
  const right = area.x + area.width - b.width - EDGE;
  const target = onLeft(b, area) ? left : right;
  const pull = b.width <= ORB_MAX || Math.abs(b.x - target) <= CARD_PULL;
  return fit({ ...b, x: pull ? target : b.x }, area);
}

/** Đổi cỡ theo nội dung: mép đang tựa đứng yên, cửa sổ nở vào phía trong màn hình. */
function resize(b, width, height, area) {
  const x = onLeft(b, area) ? b.x : b.x + b.width - width;
  return fit({ x, y: b.y, width, height }, area);
}

module.exports = { snap, resize };

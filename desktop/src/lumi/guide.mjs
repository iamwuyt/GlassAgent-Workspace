/** Nội dung Trung tâm Hướng dẫn dành cho PC. guide.json giống hệt lumi/guide.json của kho điện thoại, `on` cho biết phần nào của máy nào. */
const here = (x) => !x.on || x.on.includes('pc');

export const guideFor = (sections) => sections.map((s) => ({
  ...s,
  blocks: s.blocks.filter(here).map((b) => ({ ...b, rows: b.rows?.filter(here) })),
  links: s.links.filter((l) => l.pc).map((l) => ({ label: l.label, to: l.pc })),
}));

/** Trang Cài đặt và phần cần cuộn tới của một nút đi tắt. */
export const linkTarget = (to) => (to === 'sound' ? { tab: 'appearance', sounds: true } : { tab: to, sounds: false });

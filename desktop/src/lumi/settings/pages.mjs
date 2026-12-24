/** Danh sách Cài đặt, giống trên Android và iPhone. Mỗi nhóm cách nhau một khoảng trống. */
export const SETTINGS_LIST = [
  ['roles', 'keys', 'usage'],
  ['mobile', 'safety'],
  ['appearance', 'skills', 'memories', 'logs'],
  ['guide', 'bugs', 'update'],
];

export const TITLES = {
  roles: 'Model',
  keys: 'API Key',
  keyroles: 'Chế độ Key API',
  usage: 'Hạn mức',
  mobile: 'Thiết bị',
  safety: 'An toàn',
  appearance: 'Giao diện',
  skills: 'Kĩ Năng',
  daily: 'Quy trình có sẵn',
  schedules: 'Lịch chạy',
  mcp: 'Cổng kết nối MCP',
  memories: 'Lumi đã học',
  logs: 'Nhật ký',
  guide: 'Hướng dẫn',
  bugs: 'Báo lỗi',
  update: 'Cập nhật',
};

/** Trang con nằm trong trang nào. */
export const PARENT = { keyroles: 'keys', daily: 'skills', schedules: 'skills', mcp: 'skills' };

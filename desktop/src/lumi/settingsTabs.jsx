import React from 'react';
import { BookOpen, Cpu, ScrollText, Shield, Smartphone, Sparkles } from 'lucide-react';

/** 6 mục Cài đặt của giao diện Lumi. Mỗi mục gom những trang có sẵn, không bỏ trang nào. */
export const SETTINGS_GROUPS = [
  { label: 'Model AI', icon: Cpu, pages: [['keys', 'API Key và Model'], ['roles', 'Chia vai Model'], ['keyroles', 'Chế độ Key API'], ['usage', 'Hạn mức']] },
  { label: 'Kĩ Năng', icon: BookOpen, pages: [['skills', 'Skill / Quy trình'], ['daily', 'Quy trình có sẵn'], ['schedules', 'Lịch chạy'], ['mcp', 'MCP Servers']] },
  { label: 'Kết nối điện thoại', icon: Smartphone, pages: [['mobile', 'Kết nối điện thoại']] },
  { label: 'Giao diện', icon: Sparkles, pages: [['appearance', 'Giao diện']] },
  { label: 'Nhật ký', icon: ScrollText, pages: [['logs', 'Việc đã chạy'], ['memories', 'Bộ nhớ'], ['bugs', 'Báo lỗi']] },
  { label: 'Quyền hệ thống', icon: Shield, pages: [['safety', 'Chế độ và An toàn'], ['update', 'Cập nhật']] },
];

export function SettingsTabs({ tab, onPick }) {
  const group = SETTINGS_GROUPS.find((g) => g.pages.some(([id]) => id === tab)) || SETTINGS_GROUPS[0];
  return (
    <nav className="lumi-tabs" aria-label="Mục cài đặt">
      <div className="lumi-tab-grid">
        {SETTINGS_GROUPS.map((g) => (
          <button type="button" key={g.label} aria-current={g === group ? 'page' : undefined} onClick={() => onPick(g.pages[0][0])}>
            <g.icon size={15} /> {g.label}
          </button>
        ))}
      </div>
      {group.pages.length > 1 && (
        <div className="lumi-subtabs">
          {group.pages.map(([id, label]) => <button type="button" key={id} aria-current={id === tab ? 'page' : undefined} onClick={() => onPick(id)}>{label}</button>)}
        </div>
      )}
    </nav>
  );
}

/** Danh sách phiên Agent; bấm vào để mở nhật ký từng bước. */
export function LogList({ sessions, onOpen }) {
  if (!sessions.length) return <div className="s-card lumi-loglist-none">Chưa có việc nào. Khi Agent làm việc trên máy tính, nhật ký từng bước sẽ nằm ở đây.</div>;
  return (
    <div className="lumi-loglist">
      {sessions.map((s) => (
        <button type="button" key={s.id} onClick={() => onOpen(s.id)}>
          <span>{s.title}</span>
          <small>{s.when}</small>
        </button>
      ))}
    </div>
  );
}

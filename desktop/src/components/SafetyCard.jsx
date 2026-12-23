import React from 'react';
import { ShieldAlert } from 'lucide-react';

const TIERS = [
  ['#34d399', 'Xanh', 'Đọc, tìm kiếm và cuộn trang thì Lumi tự làm.'],
  ['#fb923c', 'Cam', 'Gửi, đăng, sửa và xóa thì hỏi bạn trước, khi đang để Xin duyệt.'],
  ['#f87171', 'Đỏ', 'Chuyển tiền, OTP, mật khẩu và số thẻ thì luôn khóa. Lumi dừng lại để bạn tự làm, kể cả khi chạy Tự động.'],
];

const STOPS = [
  ['smart_stop_mouse', 'Bạn di chuột', 'Khi Lumi đang điều khiển máy. Chuột đứng yên 6 giây là tự làm tiếp.', true],
  ['smart_stop_battery', 'Pin dưới 20%', 'Cắm sạc là tự làm tiếp.', true],
  ['smart_stop_network', 'Mất mạng', 'Có mạng lại là tự làm tiếp.', true],
  ['smart_stop_captcha', 'Gặp Captcha hoặc bước xác minh', 'Chờ bạn tự xác minh.', true],
  ['smart_stop_target', 'Đủ số bước tối đa', 'Hỏi có làm thêm không, thay vì kết thúc luôn.', false],
];

const muted = { display: 'block', fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 };

/** Ba tầng an toàn và các điều kiện Smart Stop. */
export default function SafetyCard({ settings, onChange }) {
  return (
    <div className="s-card" data-testid="safety-card">
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
        <ShieldAlert size={14} color="#f87171" /> Ba tầng an toàn
      </div>
      {TIERS.map(([color, name, text]) => (
        <div key={name} style={{ display: 'flex', gap: 9, fontSize: 12.5, lineHeight: 1.5 }}>
          <i aria-hidden="true" style={{ flex: 'none', width: 9, height: 9, marginTop: 5, borderRadius: '50%', background: color }} />
          <span><b>{name}.</b> {text}</span>
        </div>
      ))}
      <div style={{ fontWeight: 600, fontSize: 13, marginTop: 6 }}>Smart Stop: Lumi tự tạm dừng khi</div>
      {STOPS.map(([key, name, text, preset]) => (
        <label key={key} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, fontSize: 13 }}>
          <span>{name}<span style={muted}>{text}</span></span>
          <input type="checkbox" checked={settings[key] ?? preset} onChange={(e) => onChange({ [key]: e.target.checked })} />
        </label>
      ))}
    </div>
  );
}

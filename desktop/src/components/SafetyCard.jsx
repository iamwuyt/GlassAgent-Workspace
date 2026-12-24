import React from 'react';
import { ShieldAlert } from 'lucide-react';

const TIERS = [
  ['#34d399', 'Xanh', 'Đọc, tìm kiếm và cuộn trang thì Lumi tự làm.'],
  ['#fb923c', 'Cam', 'Gửi, đăng, xóa, đặt mua và chạy lệnh thì luôn hỏi bạn trước, kể cả khi chạy Tự động.'],
  ['#f87171', 'Đỏ', 'Chuyển tiền, thanh toán, OTP, mật khẩu và số thẻ thì luôn khóa. Lumi dừng lại để bạn tự làm, kể cả khi chạy Tự động.'],
];

const STOPS = [
  ['smart_stop_mouse', 'Bạn di chuột', 'Khi Lumi đang điều khiển máy. Chuột đứng yên 6 giây là tự làm tiếp.', true],
  ['smart_stop_battery', 'Pin dưới 20%', 'Cắm sạc là tự làm tiếp.', true],
  ['smart_stop_network', 'Mất mạng', 'Có mạng lại là tự làm tiếp.', true],
  ['smart_stop_captcha', 'Gặp Captcha hoặc bước xác minh', 'Chờ bạn tự xác minh.', true],
  ['smart_stop_target', 'Đủ số bước tối đa', 'Hỏi có làm thêm không, thay vì kết thúc luôn.', false],
];

const ASKS = [
  ['auto', 'Chỉ hỏi khi dễ nhầm', 'Câu không dấu, thiếu thông tin, có lệnh gần nghĩa, hoặc lệnh đổi trạng thái máy, dọn xóa và điều khiển máy khác.'],
  ['always', 'Luôn xác nhận mọi lệnh nhanh', 'Lệnh nào làm ngay tại máy cũng hỏi trước.'],
  ['off', 'Chạy ngay lệnh an toàn', 'Chỉ hỏi việc Tầng Cam.'],
];

const muted = { display: 'block', fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 };

/** Ba tầng an toàn, lúc nào Lumi hỏi lại lệnh nhanh, và các điều kiện Smart Stop. */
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
      <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, fontSize: 13 }}>
        <span>Hỏi trước việc Tầng Cam<span style={muted}>Tắt đi thì khi chạy Tự động, Lumi tự gửi, đăng, xóa, đặt mua và chạy lệnh mà không hỏi.</span></span>
        <input type="checkbox" data-testid="orange-ask" checked={settings.orange_ask ?? true} onChange={(e) => onChange({ orange_ask: e.target.checked })} />
      </label>
      <div style={{ fontWeight: 600, fontSize: 13, marginTop: 6 }}>Lumi xác nhận trước khi chạy lệnh nhanh</div>
      <div className="s-pick" role="radiogroup" aria-label="Lumi xác nhận trước khi chạy lệnh nhanh" data-testid="local-confirm">
        {ASKS.map(([key, name, text]) => (
          <label key={key}>
            <input type="radio" name="local-confirm" value={key} checked={(settings.local_confirm ?? 'auto') === key} onChange={() => onChange({ local_confirm: key })} />
            <span>{name}<span style={muted}>{text}</span></span>
          </label>
        ))}
      </div>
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

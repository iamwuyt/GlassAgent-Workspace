import React from 'react';
import { Cpu, Users } from 'lucide-react';

// Phải khớp với backend/key_roles.py TEXT_PROVIDERS (thứ tự quyết định Sub-Agent 1, 2, 3...)
const TEXT_PROVIDERS = ['gemini', 'groq', 'openrouter', 'mistral', 'deepseek', 'cloudflare', 'openai', 'anthropic'];

const STATUS_TEXT = {
  ok: 'OK',
  untested: 'chưa kiểm tra',
  quota_exceeded: 'hết hạn mức',
  invalid: 'key lỗi',
};

function activeKeys(config) {
  const out = [];
  for (const prov of TEXT_PROVIDERS) {
    for (const k of config.providers?.[prov]?.keys || []) {
      if (k.enabled && k.masked_key) out.push({ ref: `${prov}:${k.id}`, provider: prov, ...k });
    }
  }
  return out;
}

export default function KeyRolesCard({ config, onPatch }) {
  const settings = config.settings || {};
  const enabled = Boolean(settings.key_roles_enabled);
  const keys = activeKeys(config);
  const coordRef = settings.coordinator_key || '';
  const coord = keys.find((k) => k.ref === coordRef) || null;
  const subagents = keys.filter((k) => k.ref !== coordRef);

  const label = (k) => `${k.provider.toUpperCase()} · ${k.label || k.id}`;
  const status = (k) => STATUS_TEXT[k.status] || k.status || '';

  function toggle(on) {
    const patch = { key_roles_enabled: on };
    // Chưa chọn key Điều phối thì lấy key đầu tiên cho tiện
    if (on && !coord && keys.length) patch.coordinator_key = keys[0].ref;
    onPatch(patch);
  }

  return (
    <div className="s-card">
      <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, fontWeight: 600, fontSize: 13 }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          <Users size={15} color="#34d399" /> Phân vai theo API key
        </span>
        <input type="checkbox" checked={enabled} onChange={(e) => toggle(e.target.checked)} />
      </label>
      <div style={{ fontSize: 12, color: 'rgba(255,255,255,.78)' }}>
        1 key làm Điều phối (lập kế hoạch, chia việc, đổi hướng, tổng hợp kết quả). Các key còn lại làm Sub-Agent:
        trong Agent, mỗi nhánh chạy song song dùng 1 key riêng; với Trò chuyện, Tìm kiếm, Suy nghĩ, Tạo ảnh, Code và
        đọc ảnh/video, mỗi lượt gọi lần lượt dùng từng key Sub-Agent để chia đều hạn mức. Key hết hạn mức thì tự
        chuyển sang key Sub-Agent khác (khi bật "Tự xoay key").
      </div>

      {keys.length === 0 && (
        <div style={{ fontSize: 12, color: '#fbbf24' }}>Chưa có API key nào đang bật. Thêm key ở mục API Key và Model.</div>
      )}

      {enabled && keys.length > 0 && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12.5, marginTop: 4 }}>
            <Cpu size={14} color="#38bdf8" /> Key Điều phối
          </div>
          <select
            className="s-select"
            value={coord ? coord.ref : ''}
            onChange={(e) => onPatch({ coordinator_key: e.target.value })}
          >
            {!coord && <option value="">— Chọn key —</option>}
            {keys.map((k) => (
              <option key={k.ref} value={k.ref}>
                {label(k)} ({k.masked_key}){status(k) ? ` · ${status(k)}` : ''}
              </option>
            ))}
          </select>

          <div style={{ fontSize: 12.5, marginTop: 6 }}>
            Key Sub-Agent ({subagents.length})
          </div>
          {subagents.length === 0 ? (
            <div style={{ fontSize: 12, color: '#fbbf24' }}>
              Chỉ có 1 key nên key Điều phối kiêm luôn việc Sub-Agent. Thêm key để chạy song song.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {subagents.map((k, i) => (
                <div key={k.ref} style={{ fontSize: 12, display: 'flex', justifyContent: 'space-between', gap: 10 }}>
                  <span>Sub-Agent {i + 1}: {label(k)}</span>
                  <span style={{ color: k.status === 'ok' ? '#34d399' : 'rgba(255,255,255,.6)' }}>{status(k)}</span>
                </div>
              ))}
              <div style={{ fontSize: 11, color: 'rgba(255,255,255,.6)', marginTop: 2 }}>
                Model của mỗi key: model đang chọn cho vai trò nếu cùng nhà cung cấp, nếu khác thì dùng model dự phòng của nhà cung cấp đó.
                Agent có thể chia tối đa {Math.max(4, Math.min(8, subagents.length))} nhánh song song. Tắt một key ở mục API Key để bỏ nó khỏi danh sách.
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

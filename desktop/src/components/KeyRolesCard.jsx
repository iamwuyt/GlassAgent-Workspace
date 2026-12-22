import React, { useEffect, useState } from 'react';
import { Cpu, Gauge, Users } from 'lucide-react';

// Phải khớp với backend/key_roles.py TEXT_PROVIDERS (thứ tự quyết định Sub-Agent 1, 2, 3...)
const TEXT_PROVIDERS = ['gemini', 'groq', 'openrouter', 'mistral', 'deepseek', 'cloudflare', 'openai', 'anthropic'];

const SLOT_COUNT = 5;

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

// Khớp với key_roles._assign: ô chọn sẵn giữ key của mình, ô "Tự động" lấy key còn trống theo thứ tự.
function assignSlots(settings, keys, coordRef) {
  const saved = Array.isArray(settings.subagents) ? settings.subagents : [];
  const free = keys.filter((k) => k.ref !== coordRef);
  const slots = Array.from({ length: SLOT_COUNT }, (_, i) => ({ key: '', model: '', rpm: 0, ...(saved[i] || {}) }));
  const take = (ref) => {
    const at = free.findIndex((k) => k.ref === ref);
    return at >= 0 ? free.splice(at, 1)[0] : null;
  };
  const chosen = slots.map((s) => (s.key ? take(s.key) : null));
  const rows = slots.map((s, i) => ({
    ...s,
    auto: !chosen[i],
    active: chosen[i] || free.shift() || null,
  }));
  return { slots, rows, reserves: free };
}

function RpmInput({ value, onSave, label }) {
  const [text, setText] = useState(value ? String(value) : '');
  useEffect(() => setText(value ? String(value) : ''), [value]);
  function commit() {
    const n = Math.max(0, Math.min(10000, Math.floor(Number(text) || 0)));
    setText(n ? String(n) : '');
    if (n !== (value || 0)) onSave(n);
  }
  return (
    <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, whiteSpace: 'nowrap' }}>
      <input
        className="s-input"
        type="number"
        min="0"
        step="1"
        style={{ width: 84 }}
        aria-label={label}
        placeholder="Không"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      />
      lần/phút
    </label>
  );
}

export default function KeyRolesCard({ config, onPatch }) {
  const settings = config.settings || {};
  const enabled = Boolean(settings.key_roles_enabled);
  const keys = activeKeys(config);
  const coordRef = settings.coordinator_key || '';
  const coord = keys.find((k) => k.ref === coordRef) || null;
  const { slots, rows, reserves } = assignSlots(settings, keys, coordRef);
  const subagents = rows.filter((r) => r.active);

  function saveSlot(i, patch) {
    onPatch({ subagents: slots.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  }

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
          <Users size={15} color="#34d399" /> Chế độ Key API
        </span>
        <input type="checkbox" checked={enabled} onChange={(e) => toggle(e.target.checked)} />
      </label>
      <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
        Key Điều phối xử lý mọi việc ở mọi chế độ: Trò chuyện, Tìm kiếm, Suy nghĩ, Tạo ảnh, Code, đọc ảnh/video và
        Agent. Các key Sub-Agent chỉ được gọi khi cần: khi Agent chia việc thành nhiều nhánh chạy song song (mỗi nhánh
        1 key riêng), hoặc khi key đang dùng hết hạn mức và "Tự xoay key" đang bật.
      </div>

      {keys.length === 0 && (
        <div style={{ fontSize: 12, color: 'var(--p-fbbf24, #fbbf24)' }}>Chưa có API key nào đang bật. Thêm key ở mục API Key và Model.</div>
      )}

      {enabled && keys.length > 0 && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12.5, marginTop: 4 }}>
            <Cpu size={14} color="#38bdf8" /> Key Điều phối
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select
            className="s-select"
            aria-label="Key Điều phối"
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
          <RpmInput
            label="Số lần gọi mỗi phút của Điều phối"
            value={settings.coordinator_rpm}
            onSave={(rpm) => onPatch({ coordinator_rpm: rpm })}
          />
          </div>

          <div style={{ fontSize: 12.5, marginTop: 6 }}>
            Sub-Agent ({subagents.length}/{SLOT_COUNT})
          </div>
          {subagents.length === 0 ? (
            <div style={{ fontSize: 12, color: 'var(--p-fbbf24, #fbbf24)' }}>
              Chỉ có 1 key nên key Điều phối làm tất cả. Thêm key để Agent chạy được nhánh song song.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {rows.map((r, i) => (
                <div key={i} data-testid={`subagent-${i + 1}`} style={{ display: 'flex', flexDirection: 'column', gap: 4, marginBottom: 4 }}>
                  <div style={{ fontSize: 12, display: 'flex', justifyContent: 'space-between', gap: 10 }}>
                    <span>Sub-Agent {i + 1}{r.active ? `: ${label(r.active)}` : ': chưa có key'}</span>
                    {r.active && (
                      <span style={{ color: r.active.status === 'ok' ? 'var(--p-34d399, #34d399)' : 'rgb(var(--ink, 255 255 255) / .6)' }}>{status(r.active)}</span>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <select
                      className="s-select"
                      aria-label={`Key của Sub-Agent ${i + 1}`}
                      value={r.auto ? '' : r.key}
                      onChange={(e) => saveSlot(i, { key: e.target.value, model: '' })}
                    >
                      <option value="">Tự động (key còn trống)</option>
                      {keys
                        .filter((k) => k.ref !== coordRef && !rows.some((o, j) => j !== i && !o.auto && o.key === k.ref))
                        .map((k) => (
                          <option key={k.ref} value={k.ref}>{label(k)} ({k.masked_key})</option>
                        ))}
                    </select>
                    <select
                      className="s-select"
                      aria-label={`Model của Sub-Agent ${i + 1}`}
                      disabled={r.auto}
                      title={r.auto ? 'Chọn key trước để chọn model riêng' : undefined}
                      value={r.auto ? '' : r.model}
                      onChange={(e) => saveSlot(i, { model: e.target.value })}
                    >
                      <option value="">Model tự động</option>
                      {!r.auto && [...new Set([r.model, ...(config.providers?.[r.active.provider]?.cached_models || [])])]
                        .filter(Boolean)
                        .map((m) => <option key={m} value={m}>{m}</option>)}
                    </select>
                    <RpmInput
                      label={`Số lần gọi mỗi phút của Sub-Agent ${i + 1}`}
                      value={r.rpm}
                      onSave={(rpm) => saveSlot(i, { rpm })}
                    />
                  </div>
                </div>
              ))}
              {reserves.length > 0 && (
                <div style={{ fontSize: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                  <span>Key dự phòng ({reserves.length}): mỗi key</span>
                  <RpmInput
                    label="Số lần gọi mỗi phút của mỗi key dự phòng"
                    value={settings.reserve_rpm}
                    onSave={(rpm) => onPatch({ reserve_rpm: rpm })}
                  />
                </div>
              )}
              <div style={{ fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .6)', marginTop: 2 }}>
                Model tự động: model đang chọn cho vai trò nếu cùng nhà cung cấp, nếu khác thì dùng model dự phòng của nhà cung cấp đó.
                Agent có thể chia tối đa {Math.max(4, subagents.length)} nhánh song song. Tắt một key ở mục API Key để bỏ nó khỏi danh sách.
              </div>
            </div>
          )}
          <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', display: 'flex', gap: 7, marginTop: 4 }}>
            <Gauge size={14} color="#fbbf24" style={{ flexShrink: 0, marginTop: 2 }} />
            <span>
              Để trống số lần/phút là không giới hạn. Khi 1 key đủ số lần, app chuyển sang key còn lượt nếu "Tự xoay key"
              đang bật; hết key rảnh thì chờ rồi chạy tiếp, thời gian chờ không tính vào giới hạn thời gian của Agent.
              Gemini tính hạn mức theo dự án, Groq theo tổ chức: các key chung dự án hoặc tổ chức phải chia nhau 1 hạn mức,
              nên hãy đặt số nhỏ hơn cho từng key.
            </span>
          </div>
        </>
      )}
    </div>
  );
}

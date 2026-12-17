import React, { useRef, useState } from 'react';
import { Download, Upload } from 'lucide-react';
import { api } from '../services/api';

export default function BackupRestoreCard({ onImported }) {
  const [includeKeys, setIncludeKeys] = useState(false);
  const [includeSessions, setIncludeSessions] = useState(true);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const fileRef = useRef(null);

  async function handleExport() {
    setBusy(true);
    setMsg('');
    try {
      const res = await api.exportBackup(includeKeys, includeSessions);
      const payload = res?.backup || res;
      const keyCount = Object.values(payload?.config?.provider_keys || {}).reduce(
        (acc, arr) => acc + (Array.isArray(arr) ? arr.length : 0),
        0
      );
      const sessCount = Array.isArray(payload?.sessions) ? payload.sessions.length : 0;
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const d = new Date();
      const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
      a.href = url;
      a.download = `glassagent-backup-${stamp}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setMsg(
        `Đã xuất cấu hình (${includeKeys ? `${keyCount} API key` : 'ẩn API key'}${includeSessions ? `, ${sessCount} cuộc trò chuyện` : ''}).`
      );
    } catch (err) {
      setMsg(`Lỗi xuất cấu hình: ${err.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function handleFileChange(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setBusy(true);
    setMsg('');
    try {
      const raw = await file.text();
      const parsed = JSON.parse(raw);
      const res = await api.importBackup(parsed, true, false);
      const s = res?.summary || {};
      const parts = [
        `${s.memories || 0} ghi nhớ`,
        `${s.playbooks || 0} quy trình`,
        `${s.schedules || 0} lịch chạy`,
      ];
      if (s.sessions) parts.push(`${s.sessions} hội thoại`);
      if (s.keys) parts.push(`${s.keys} API key`);
      const secNote = s.skipped_dangerous
        ? ' (Đã tự động bỏ qua quyền tự chạy lệnh và MCP từ tệp để bảo mật).'
        : '.';
      setMsg(`Đã khôi phục thành công: ${parts.join(', ')}${secNote}`);
      if (onImported) await onImported();
    } catch (err) {
      setMsg(`Lỗi nhập tệp JSON: ${err.message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card-box backup-restore-card">
      <div className="card-title">Sao lưu và khôi phục cấu hình (JSON)</div>
      <div className="card-hint">
        Xuất hoặc nhập cài đặt, Bộ nhớ, Skill/Quy trình, Lịch chạy và lịch sử chat sang máy mới. Khi khôi phục, hệ thống tự chặn quyền chạy lệnh tự động và MCP lạ để đảm bảo an toàn.
      </div>

      <label className="backup-key-toggle">
        <input
          type="checkbox"
          checked={includeSessions}
          onChange={(e) => setIncludeSessions(e.target.checked)}
        />
        <span>Bao gồm lịch sử trò chuyện</span>
      </label>

      <label className="backup-key-toggle">
        <input
          type="checkbox"
          checked={includeKeys}
          onChange={(e) => setIncludeKeys(e.target.checked)}
        />
        <span>Bao gồm API Key khi xuất (chỉ dùng cá nhân, không chia sẻ tệp)</span>
      </label>

      <div className="backup-actions-row">
        <button type="button" className="mini-btn peach" disabled={busy} onClick={handleExport}>
          <Download size={13} /> Xuất cấu hình (.json)
        </button>
        <button
          type="button"
          className="mini-btn"
          disabled={busy}
          onClick={() => fileRef.current?.click()}
        >
          <Upload size={13} /> Nhập cấu hình (.json)
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".json,application/json"
          style={{ display: 'none' }}
          onChange={handleFileChange}
        />
      </div>

      {msg && <div className="backup-status-msg">{msg}</div>}
    </div>
  );
}

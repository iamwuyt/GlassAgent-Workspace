import React, { useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { api } from '../services/api';

/** Thói quen câu lệnh Lumi đã học từ thẻ hỏi lại. Chỉ nằm trong máy này. */
export default function HabitsCard() {
  const [rows, setRows] = useState(null);
  const [gone, setGone] = useState(null); // dòng vừa xóa, để hoàn tác
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState('');

  async function run(job) {
    setError('');
    try {
      setRows((await job()).habits);
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    }
  }
  useEffect(() => { run(api.listHabits); }, []);

  const forget = async (row) => { if (await run(() => api.forgetHabit(row.said))) setGone(row); };
  const undo = async () => { if (await run(() => api.restoreHabit(gone))) setGone(null); };
  const clear = async () => { setAsking(false); if (await run(api.clearHabits)) setGone(null); };

  return (
    <div className="s-card lumi-habits" data-testid="lumi-habits">
      <h4>Thói quen câu lệnh Lumi đã học</h4>
      <p>Lumi nhớ cách bạn chọn trên thẻ hỏi lại, lần sau nói đúng câu đó thì làm luôn. Danh sách chỉ nằm trong máy này. Việc Tầng Cam vẫn luôn hỏi.</p>
      {error && <p role="alert">{error}</p>}
      {rows && !rows.length && <p>Chưa có câu nào.</p>}
      {rows?.length > 0 && (
        <ul>
          {rows.map((r) => (
            <li key={r.said}>
              <span><b>“{r.said}”</b><span>{r.name}</span></span>
              <small>{r.count} lần</small>
              <button type="button" className="sb-icon-btn" aria-label={`Xóa thói quen ${r.said}`} title="Xóa" onClick={() => forget(r)}><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      {gone && <div className="lumi-habits-bar" role="status"><span>Đã xóa “{gone.said}”.</span><button type="button" className="mini-btn" onClick={undo}>Hoàn tác</button></div>}
      {rows?.length > 0 && (asking ? (
        <div className="lumi-habits-bar">
          <span>Xóa cả {rows.length} thói quen? Việc này không hoàn tác được.</span>
          <button type="button" className="mini-btn danger" onClick={clear}>Xóa tất cả</button>
          <button type="button" className="mini-btn" onClick={() => setAsking(false)}>Giữ lại</button>
        </div>
      ) : <button type="button" className="mini-btn" onClick={() => setAsking(true)}>Xóa tất cả thói quen</button>)}
    </div>
  );
}

// Điểm vào của chế độ PREVIEW (preview.html). App thật (index.html → src/main.jsx) không đổi.
import { USE_REAL_BACKEND, previewControls } from './mockBackend';
import React, { useState } from 'react';
import ReactDOM from 'react-dom/client';
import App from '../App';
import '../styles/liquid-glass.css';
import '../styles/minibar.css';
import '../styles/enhancements.css';
import '../styles/readability.css';
import '../styles/lumi.css';
import '../styles/settings.css';
import './preview-bar.css';

function PreviewBar() {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState(!USE_REAL_BACKEND && previewControls.phoneConnected());
  if (!open) {
    return (
      <button className="pv-chip" onClick={() => setOpen(true)} title="Bảng điều khiển preview">
        PREVIEW · {USE_REAL_BACKEND ? 'backend thật' : 'dữ liệu giả'}
      </button>
    );
  }
  return (
    <div className="pv-panel">
      <div className="pv-head">
        <b>Preview {USE_REAL_BACKEND ? '(backend thật)' : '(dữ liệu giả)'}</b>
        <button onClick={() => setOpen(false)} aria-label="Thu gọn">×</button>
      </div>
      {USE_REAL_BACKEND ? (
        <p>Đang nối với backend Python ở 127.0.0.1:8765. Mọi thao tác là thật.</p>
      ) : (
        <>
          <p>Gõ thử ở ô chat. Agent: <code>approve_each</code> sẽ hỏi duyệt ở bước 2. Thêm <code>#quota</code> hoặc <code>#lỗi</code> vào câu lệnh để thử luồng hết quota / lỗi.</p>
          <div className="pv-group">Giả lập điện thoại</div>
          <button onClick={() => { previewControls.togglePhone(); setPhone(previewControls.phoneConnected()); }}>
            {phone ? 'Ngắt điện thoại' : 'Kết nối điện thoại'}
          </button>
          <button disabled={!phone} onClick={previewControls.phoneSendsSkill}>Điện thoại gửi Kĩ Năng</button>
          <button disabled={!phone} onClick={previewControls.phoneClipboard}>Điện thoại gửi clipboard</button>
          <button disabled={!phone} onClick={previewControls.phoneVoice}>Điện thoại ra lệnh giọng nói</button>
          <div className="pv-group">Khác</div>
          <button onClick={previewControls.resetData}>Làm mới dữ liệu giả</button>
        </>
      )}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
    <PreviewBar />
  </React.StrictMode>
);

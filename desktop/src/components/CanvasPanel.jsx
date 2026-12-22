import React, { useEffect, useState } from 'react';
import {
  Play,
  Copy,
  Download,
  X,
  Monitor,
  Tablet,
  Smartphone,
  Code2,
  Eye,
  Columns2,
  Check,
  Terminal,
} from 'lucide-react';
import { sound } from '../lumi/sound';
import { api } from '../services/api';

const LANG_OPTIONS = [
  { id: 'html', label: 'HTML / Web', ext: 'html' },
  { id: 'python', label: 'Python', ext: 'py' },
  { id: 'javascript', label: 'JavaScript (Node)', ext: 'js' },
  { id: 'powershell', label: 'PowerShell', ext: 'ps1' },
  { id: 'cpp', label: 'C++', ext: 'cpp' },
  { id: 'c', label: 'C', ext: 'c' },
  { id: 'bash', label: 'Bash', ext: 'sh' },
  { id: 'css', label: 'CSS', ext: 'css' },
  { id: 'sql', label: 'SQL', ext: 'sql' },
];

export default function CanvasPanel({ artifact, onClose, onChangeArtifact }) {
  const [code, setCode] = useState(artifact?.code || '');
  const [language, setLanguage] = useState(artifact?.language || 'html');
  const [viewMode, setViewMode] = useState(
    (artifact?.language || 'html') === 'html' ? 'preview' : 'split'
  );
  const [viewport, setViewport] = useState('desktop'); // desktop | tablet | mobile
  const [previewKey, setPreviewKey] = useState(0);
  const [stdinVal, setStdinVal] = useState('');
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!artifact) return;
    const nextLang = (artifact.language || 'html').toLowerCase();
    setCode(artifact.code || '');
    setLanguage(nextLang);
    setViewMode(nextLang === 'html' ? 'preview' : 'split');
    setRunResult(null);
    setPreviewKey((k) => k + 1);
  }, [artifact]);

  if (!artifact) return null;

  const isHtml = language === 'html' || language === 'htm';
  const looksLikeHtml = /<(?:!doctype|html|head|body|div|canvas|svg|script|style|main|section|h[1-6]|p|button|table|form)\b/i.test(code);

  async function handleRun() {
    if (isHtml) {
      setPreviewKey((k) => k + 1);
      if (viewMode === 'code') setViewMode('split');
      return;
    }
    setRunning(true);
    setRunResult(null);
    try {
      const res = await api.runCode(language, code, stdinVal);
      setRunResult(res);
      if (viewMode === 'code') setViewMode('split');
    } catch (err) {
      setRunResult({ ok: false, stdout: '', stderr: err.message, exit_code: 1, elapsed_ms: 0 });
    } finally {
      setRunning(false);
    }
  }

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      sound.sfx('copy_clip');
      setTimeout(() => setCopied(false), 1600);
    } catch (_) {}
  }

  function handleDownload() {
    const meta = LANG_OPTIONS.find((l) => l.id === language) || { ext: 'txt' };
    const blob = new Blob([code], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `glass-studio.${meta.ext}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function handleCodeEdit(nextCode) {
    setCode(nextCode);
    onChangeArtifact?.({ ...artifact, language, code: nextCode });
  }

  const iframeWidth =
    viewport === 'mobile' ? '390px' : viewport === 'tablet' ? '768px' : '100%';

  return (
    <aside className="canvas-panel no-drag">
      <div className="canvas-head">
        <div className="canvas-title-wrap">
          <Code2 size={15} className="canvas-brand-icon" />
          <span className="canvas-title" title={artifact.title || 'Canvas Studio'}>
            {artifact.title || 'Canvas Studio'}
          </span>
          <select
            className="canvas-lang-select"
            value={language}
            onChange={(e) => {
              const nextL = e.target.value;
              setLanguage(nextL);
              if (nextL === 'html' && !/<(?:!doctype|html|head|body|div|canvas|svg|script|style)\b/i.test(code)) {
                setViewMode('split');
              }
              onChangeArtifact?.({ ...artifact, language: nextL, code });
            }}
          >
            {LANG_OPTIONS.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </select>
        </div>

        <div className="canvas-actions">
          <div className="canvas-seg">
            <button
              className={`canvas-seg-btn ${viewMode === 'preview' ? 'active' : ''}`}
              onClick={() => setViewMode('preview')}
              title={isHtml ? 'Xem trước' : 'Kết quả'}
            >
              <Eye size={12.5} />
            </button>
            <button
              className={`canvas-seg-btn ${viewMode === 'split' ? 'active' : ''}`}
              onClick={() => setViewMode('split')}
              title="Chia đôi Code và Kết quả"
            >
              <Columns2 size={12.5} />
            </button>
            <button
              className={`canvas-seg-btn ${viewMode === 'code' ? 'active' : ''}`}
              onClick={() => setViewMode('code')}
              title="Chỉ xem Code"
            >
              <Code2 size={12.5} />
            </button>
          </div>

          {isHtml && viewMode !== 'code' && (
            <div className="canvas-seg">
              <button
                className={`canvas-seg-btn ${viewport === 'desktop' ? 'active' : ''}`}
                onClick={() => setViewport('desktop')}
                title="Desktop"
              >
                <Monitor size={12.5} />
              </button>
              <button
                className={`canvas-seg-btn ${viewport === 'tablet' ? 'active' : ''}`}
                onClick={() => setViewport('tablet')}
                title="Tablet (768px)"
              >
                <Tablet size={12.5} />
              </button>
              <button
                className={`canvas-seg-btn ${viewport === 'mobile' ? 'active' : ''}`}
                onClick={() => setViewport('mobile')}
                title="Mobile (390px)"
              >
                <Smartphone size={12.5} />
              </button>
            </div>
          )}

          <button
            className="mini-btn success canvas-run-btn"
            onClick={handleRun}
            disabled={running}
            title={isHtml ? 'Tải lại xem trước' : 'Chạy mã lệnh'}
          >
            <Play size={12} /> {running ? 'Đang chạy...' : 'Chạy'}
          </button>
          <button className="canvas-icon-btn" onClick={handleCopy} title="Copy code">
            {copied ? <Check size={13.5} color="#34d399" /> : <Copy size={13.5} />}
          </button>
          <button className="canvas-icon-btn" onClick={handleDownload} title="Tải file">
            <Download size={13.5} />
          </button>
          <button className="canvas-icon-btn" onClick={onClose} title="Đóng Canvas">
            <X size={14} />
          </button>
        </div>
      </div>

      <div className={`canvas-body mode-${viewMode}`}>
        {viewMode !== 'preview' && (
          <div className="canvas-editor-pane">
            <textarea
              className="canvas-editor"
              spellCheck={false}
              value={code}
              onChange={(e) => handleCodeEdit(e.target.value)}
              placeholder="Nhập hoặc chỉnh sửa mã nguồn tại đây..."
            />
            {!isHtml && (
              <div className="canvas-stdin-bar">
                <span style={{ fontSize: 11, color: 'rgba(255,255,255,.78)' }}>STDIN:</span>
                <input
                  className="canvas-stdin-input"
                  value={stdinVal}
                  onChange={(e) => setStdinVal(e.target.value)}
                  placeholder="Dữ liệu đầu vào (tùy chọn)..."
                />
              </div>
            )}
          </div>
        )}

        {viewMode !== 'code' && (
          <div className="canvas-preview-pane">
            {isHtml ? (
              looksLikeHtml ? (
                <div className="canvas-iframe-stage">
                  <iframe
                    key={previewKey}
                    title="GlassAgent Web Preview"
                    className="canvas-iframe"
                    style={{ width: iframeWidth }}
                    sandbox="allow-scripts allow-forms allow-modals allow-popups"
                    srcDoc={code}
                  />
                </div>
              ) : (
                <div className="canvas-console" style={{ justifyContent: 'center', alignItems: 'center', padding: 24, textAlign: 'center', gap: 12 }}>
                  <div style={{ fontSize: 13.5, fontWeight: 600, color: '#f8fafc' }}>
                    Mã hiện tại chưa phải định dạng HTML / Web
                  </div>
                  <div style={{ fontSize: 12, color: 'rgba(226, 232, 240, 0.82)', maxWidth: 360, lineHeight: 1.55 }}>
                    Khung Xem trước chỉ chạy mã HTML/CSS/JavaScript. Hãy chọn đúng ngôn ngữ (ví dụ Python) rồi bấm Chạy, hoặc yêu cầu AI viết lại bằng HTML/Web để chơi trực tiếp.
                  </div>
                  <button
                    type="button"
                    className="mini-btn peach"
                    onClick={() => {
                      const detected = /\b(?:def |import |print\()/.test(code) ? 'python' : 'javascript';
                      setLanguage(detected);
                      setViewMode('split');
                      onChangeArtifact?.({ ...artifact, language: detected, code });
                    }}
                  >
                    Chuyển về đúng ngôn ngữ để chạy
                  </button>
                </div>
              )
            ) : (
              <div className="canvas-console">
                <div className="canvas-console-head">
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <Terminal size={12.5} /> Kết quả thực thi ({language})
                  </span>
                  {runResult && (
                    <span style={{ fontSize: 11, color: runResult.ok ? '#6ee7b7' : '#fda4af' }}>
                      {runResult.ok ? 'Thành công' : `Lỗi (mã ${runResult.exit_code})`} · {runResult.elapsed_ms}ms
                    </span>
                  )}
                </div>
                <pre className="canvas-console-out">
                  {!runResult
                    ? 'Bấm nút "Chạy" ở góc trên để thực thi mã nguồn trực tiếp trên máy.'
                    : [
                        runResult.stdout || '',
                        runResult.stderr ? `\n[STDERR]\n${runResult.stderr}` : '',
                      ]
                        .join('')
                        .trim() || '(Chương trình chạy xong, không có đầu ra)'}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

import React, { useEffect, useRef, useState } from 'react';
import { comboOf, showCombo } from '../hotkey.mjs';
import { LUMI_EYES, LUMI_LOOKS, LUMI_WALLPAPERS, WALLPAPER_AUTO, lumiSettings } from '../looks';
import { sound } from '../sound';
import { TIMBRES } from '../soundEngine.mjs';
import { api } from '../../services/api';
import { Choice, Dot, Field, Fold, Group, Page, Row, Slider, Small, Toggle } from './parts';

const STOPS = [
  ['smart_stop_mouse', 'Bạn di chuột', true],
  ['smart_stop_battery', 'Pin dưới 20%', true],
  ['smart_stop_network', 'Mất mạng', true],
  ['smart_stop_captcha', 'Gặp Captcha', true],
  ['smart_stop_target', 'Đủ số bước', false],
];
const ASKS = [['auto', 'Khi dễ nhầm'], ['always', 'Luôn hỏi'], ['off', 'Chỉ việc Tầng Cam']];

export function SafetyPage({ title, config, setConfig, patch, attempt, close, onMinimizeToPill }) {
  const { settings } = config;
  const allowed = config.always_allowed_actions || [];
  const revoke = (act) => attempt(async () => setConfig((await api.revokeAlwaysAllowed(act)).config));
  return (
    <Page title={title}>
      <Group data-testid="safety-tiers">
        <Row dot="ok" name="Đọc, tìm, cuộn" value="Tự làm" />
        <Toggle
          dot="wait" name="Hỏi trước khi gửi, đăng, xóa, mua" sub={settings.orange_ask === false && 'Đang tắt: ở chế độ Tự động, Lumi tự làm và tự chạy lệnh mà không hỏi.'}
          data-testid="orange-ask" checked={settings.orange_ask ?? true} onChange={(orange_ask) => patch({ orange_ask })}
        />
        <Row dot="bad" name="Tiền, OTP, mật khẩu" value="Luôn khóa" />
      </Group>
      <Group title="Hỏi lại lệnh nhanh">
        <Choice label="Hỏi lại lệnh nhanh" showLabel={false} data-testid="local-confirm" items={ASKS} value={settings.local_confirm ?? 'auto'} onPick={(local_confirm) => patch({ local_confirm })} />
      </Group>
      <Group title="Tự dừng khi" data-testid="smart-stop">
        {STOPS.map(([key, name, preset]) => <Toggle key={key} name={name} checked={settings[key] ?? preset} onChange={(on) => patch({ [key]: on })} />)}
      </Group>
      <Group title="Khi Agent chạy">
        <label className="set-row"><span className="set-name">Số bước tối đa</span><Field type="number" className="num" min={5} max={300} value={settings.max_steps} onSave={(text) => patch({ max_steps: Number(text) || 60 })} /></label>
        <label className="set-row"><span className="set-name">Giới hạn thời gian (giây)</span><Field type="number" className="num" min={0} max={7200} placeholder="Không" value={settings.default_time_limit_sec || ''} onSave={(text) => patch({ default_time_limit_sec: Number(text) || 0 })} /></label>
        <Toggle name="Báo khi xong việc hoặc cần duyệt" checked={settings.notify_done !== false} onChange={(notify_done) => patch({ notify_done })} />
        <Toggle name="Tự thu thành Mini-Bar" checked={Boolean(settings.auto_minimize_to_pill)} onChange={(on) => patch({ auto_minimize_to_pill: on })} />
        <Row name="Mini-Bar"><Small onClick={() => { close(); onMinimizeToPill(); }}>Thu gọn ngay</Small></Row>
      </Group>
      {allowed.length > 0 && (
        <Group title="Đã chọn luôn cho phép">
          {allowed.map((act) => <Row key={act} name={act}><Small onClick={() => revoke(act)}>Thu hồi</Small></Row>)}
        </Group>
      )}
    </Page>
  );
}

const SOUND_GROUPS = [['task', 'Công việc'], ['safety', 'An toàn'], ['mood', 'Biểu cảm'], ['ui', 'Thao tác'], ['intro', 'Mở và đóng app']];
const named = (list) => list.map((x) => [x.id, x.name]);

function SoundGroup({ settings, patch, browse }) {
  const box = useRef(null);
  useEffect(() => { if (browse) box.current.scrollIntoView({ block: 'start' }); }, []);
  const on = settings.glass_sound !== false;
  const then = async (change, preview) => { await patch(change); setTimeout(preview, 60); };
  return (
    <div ref={box}>
      <Group title="Âm thanh" data-testid="lumi-sound">
        <Toggle name="Tiếng của Lumi" checked={on} onChange={(glass_sound) => then({ glass_sound }, () => sound.sfx('boot'))} />
        {on && (
          <>
            <Choice label="Âm sắc" items={named(TIMBRES)} value={settings.sound_timbre || 'glass'} onPick={(id) => then({ sound_timbre: id }, () => sound.sfx('done'))} />
            <Slider name="Hiệu ứng" value={settings.sound_volume ?? 75} data-testid="sound-volume" onSave={(v) => then({ sound_volume: v }, () => sound.sfx('done'))} />
            <Slider name="Nhạc" value={settings.music_volume ?? 62} data-testid="music-volume" onSave={(v) => then({ music_volume: v }, () => sound.track('sunset'))} />
            <Fold title="Nghe thử" open={browse}>
              <h4>Nhạc theo tác vụ</h4>
              <div className="set-chips">{Object.entries(sound.data.tracks).map(([id, s]) => <Small key={id} onClick={() => sound.track(id)}>{s.name}</Small>)}</div>
              {SOUND_GROUPS.map(([group, name]) => (
                <React.Fragment key={group}>
                  <h4>{name}</h4>
                  <div className="set-chips">{Object.entries(sound.data.sfx).filter(([, s]) => s.group === group).map(([id, s]) => <Small key={id} onClick={() => { sound.stopMusic(); sound.sfx(id); }}>{s.name}</Small>)}</div>
                </React.Fragment>
              ))}
            </Fold>
          </>
        )}
      </Group>
    </div>
  );
}

/** Phím gọi Lumi từ bất kỳ cửa sổ nào: bấm vào rồi nhấn tổ hợp phím mới. */
function HotkeyRow() {
  const el = window.glassElectron?.hotkeyGet ? window.glassElectron : null;
  const [state, setState] = useState(null);
  const [listening, setListening] = useState(false);
  const [bad, setBad] = useState(false);
  useEffect(() => { el?.hotkeyGet().then(setState); }, []);
  useEffect(() => {
    if (!listening) return undefined;
    el.hotkeyListen(true);
    const onKey = (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === 'Escape') { setListening(false); return; }
      const combo = comboOf(e);
      if (!combo) return;
      el.hotkeySet(combo).then((next) => {
        setBad(!next.ok);
        setState(next);
        if (next.ok) setListening(false);
      });
    };
    window.addEventListener('keydown', onKey, true);
    return () => { window.removeEventListener('keydown', onKey, true); el.hotkeyListen(false); };
  }, [listening]);
  if (!state) return null;
  const note = bad ? 'Tổ hợp phím cần có Ctrl, Alt hoặc Win.'
    : !state.active && !listening ? `App khác đang giữ ${showCombo(state.wanted)}. Hãy chọn phím khác.`
      : state.active && state.active !== state.wanted && `App khác đang giữ ${showCombo(state.wanted)}, Lumi tạm dùng phím này.`;
  return (
    <Row name="Phím gọi Lumi" sub={note} data-testid="hotkey">
      <Small aria-pressed={listening} onClick={() => { setBad(false); setListening(!listening); }}>{listening ? 'Nhấn phím mới' : showCombo(state.active || state.wanted)}</Small>
    </Row>
  );
}

export function LookPage({ title, config, patch, browseSounds }) {
  const { settings } = config;
  const lumi = lumiSettings(settings);
  const pickLook = (id) => {
    if (id === 'dark') sound.track('night');
    sound.sfx('theme_switch');
    patch({ lumi_look: id });
  };
  return (
    <Page title={title}>
      <Group>
        <Choice label="Màu" items={named(LUMI_LOOKS)} value={lumi.look} onPick={pickLook} />
        <Choice label="Hình nền" items={named(WALLPAPER_AUTO)} value={lumi.auto} onPick={(id) => patch({ lumi_wallpaper_auto: id })} />
        <div className="set-walls">
          {LUMI_WALLPAPERS.map((w) => {
            const on = lumi.auto === 'off' && lumi.wallpaper.id === w.id;
            return (
              <button key={w.id} type="button" className={on ? 'on' : undefined} aria-pressed={on} onClick={() => patch({ lumi_wallpaper: w.id, lumi_wallpaper_auto: 'off' })}>
                <span style={{ background: w.css }} />{w.name}
              </button>
            );
          })}
        </div>
      </Group>
      <Group title="Lumi">
        <Choice label="Màu mắt" items={named(LUMI_EYES)} value={lumi.eyes} onPick={(id) => { sound.sfx('blink'); patch({ lumi_eyes: id }); }} />
        <Toggle name="Nhìn theo con trỏ chuột" checked={settings.lumi_gaze !== false} onChange={(lumi_gaze) => patch({ lumi_gaze })} />
        <Toggle name="Chào khi mở app" checked={settings.intro_on_open !== false} onChange={(intro_on_open) => patch({ intro_on_open })} />
        <label className="set-row"><span className="set-name">Tên bạn</span><Field value={settings.user_name || ''} placeholder="Để Lumi chào" onSave={(text) => patch({ user_name: text.trim() })} /></label>
      </Group>
      <SoundGroup settings={settings} patch={patch} browse={browseSounds} />
      <Group title="Cửa sổ">
        <HotkeyRow />
        <Slider name="Độ đục" min={70} value={settings.glass_opacity ?? 100} onSave={(v) => patch({ glass_opacity: v })} />
        <Slider name="Độ mờ kính" min={4} max={32} unit=" px" value={settings.glass_blur ?? 14} onSave={(v) => patch({ glass_blur: v })} />
        <Toggle name="Luôn nằm trên cùng" checked={Boolean(settings.glass_always_on_top)} onChange={(on) => patch({ glass_always_on_top: on })} />
        <Toggle name="Viền khúc xạ" checked={settings.glass_prismatic_rim !== false} onChange={(on) => patch({ glass_prismatic_rim: on })} />
        <Toggle name="Hiện thêm chế độ Viết Code" checked={settings.app_mode === 'pro'} onChange={(on) => patch({ app_mode: on ? 'pro' : 'basic' })} />
      </Group>
    </Page>
  );
}

export function LogPage({ title, sessions, onOpen }) {
  return (
    <Page title={title}>
      {!sessions.length && <p className="set-empty">Chưa có việc nào.</p>}
      <Group data-testid="log-list">{sessions.map((s) => <Row key={s.id} name={s.title} value={s.when} onClick={() => onOpen(s.id)} />)}</Group>
    </Page>
  );
}

const BUSY = new Set(['download', 'verify', 'extract', 'apply', 'deps', 'build']);
function versionLabel(v) {
  if (!v) return 'Không rõ';
  const parts = [v.run && `#${v.run}`, v.sha && String(v.sha).slice(0, 7), v.builtAt && new Date(v.builtAt).toLocaleDateString('vi-VN')].filter(Boolean);
  return parts.join(' · ') || 'Không rõ';
}

/** Kiểm tra và tự cập nhật bản mới nhất trên GitHub (nhánh main). */
export function UpdatePage({ title }) {
  const el = window.glassElectron?.updateInfo ? window.glassElectron : null;
  const [info, setInfo] = useState(null);
  const [check, setCheck] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const [checking, setChecking] = useState(false);
  const alive = useRef(true);

  async function look() {
    setChecking(true);
    setError('');
    const res = await el.updateCheck();
    if (!alive.current) return;
    setChecking(false);
    if (res?.ok) setCheck(res);
    else setError(res?.error || 'Không kiểm tra được bản mới.');
  }
  async function install() {
    setError('');
    setStatus({ phase: 'download', message: 'Đang bắt đầu...', percent: 0 });
    const res = await el.updateRun();
    if (!alive.current) return;
    if (res?.ok) setStatus(res.status);
    else { setError(res?.error || 'Cập nhật thất bại.'); setStatus(null); }
  }
  useEffect(() => {
    alive.current = true;
    if (!el) return undefined;
    el.updateInfo().then((i) => {
      if (!alive.current) return;
      setInfo(i);
      if (i?.status && i.status.phase !== 'idle') setStatus(i.status);
      if (i?.lastCheck) setCheck(i.lastCheck);
    });
    const off = el.onUpdateStatus((st) => alive.current && setStatus(st));
    look();
    return () => { alive.current = false; off?.(); };
  }, []);

  if (!el) return <Page title={title}><p className="set-empty">Chỉ cập nhật được trong app trên Windows.</p></Page>;
  const current = check?.current || info?.current;
  const phase = status?.phase;
  const busy = BUSY.has(phase);
  const blocked = phase === 'blocked';
  const done = phase === 'done' || phase === 'ready' || blocked;
  let button = null;
  if (done) button = [blocked ? 'Thử cài lại' : 'Khởi động lại', () => el.updateRestart()];
  else if (busy) button = ['Đang cập nhật...', null];
  else if (check?.hasUpdate) button = ['Cập nhật ngay', install];
  return (
    <Page title={title} action={button && <button type="button" className="set-main" disabled={!button[1]} onClick={button[1]}>{button[0]}</button>}>
      <Group>
        <Row name="Bản đang dùng" value={versionLabel(current)} />
        {check?.hasUpdate && <Row dot="wait" name="Bản mới" value={versionLabel(check.latest)} />}
        {!check?.hasUpdate && !busy && !done && (
          <Row name={checking ? 'Đang kiểm tra...' : check ? 'Đã là bản mới nhất' : 'Chưa kiểm tra'}><Small disabled={checking} onClick={look}>Kiểm tra lại</Small></Row>
        )}
      </Group>
      {status?.message && <p className={phase === 'error' || blocked ? 'set-problem' : 'set-empty'} role="status">{status.message}</p>}
      {busy && <progress className="set-progress" max={100} value={status.percent || 0} />}
      {error && <p className="set-problem" role="alert">{error}</p>}
      {check?.hasUpdate && check.changes?.length > 0 && (
        <Group title="Có gì mới">{check.changes.map((c) => <p className="set-change" key={c.sha + c.title}><Dot tone="off" />{c.title}</p>)}</Group>
      )}
    </Page>
  );
}

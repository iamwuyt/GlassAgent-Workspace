import React, { useEffect, useMemo, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { api } from '../../services/api';
import { sound } from '../sound';
import { Empty, Fold, Group, Main, More, Page, Row, Small } from './parts';

const SKILL_CONVERTER_PROMPT = `Hãy đóng vai Kỹ sư chuyển đổi Skill cho GlassAgent (Windows 10/11 Desktop Agent).
Dưới đây là Skill / Quy trình thao tác có sẵn từ AI khác (Claude in Chrome, Antigravity, hoặc hướng dẫn công việc của tôi).
Hãy chuyển đổi nó thành ĐÚNG 1 khối JSON (hoặc mảng JSON nếu có nhiều skill) theo chuẩn của GlassAgent để tôi nạp trực tiếp vào app:

{
  "title": "Tên ngắn gọn của chương trình / skill",
  "keywords": ["từ khóa 1", "từ khóa 2", "từ khóa 3"],
  "preferred_mode": "browser_cdp hoặc desktop_vision (chọn browser_cdp cho mọi việc trên web/Chrome; chọn desktop_vision cho phần mềm Windows hoặc trang có CAPTCHA)",
  "prompt_template": "Câu lệnh mẫu đầy đủ bằng tiếng Việt để khi bấm Chạy là GlassAgent thực thi ngay",
  "steps": [
    "Bước 1: Mở URL hoặc ứng dụng...",
    "Bước 2: Thao tác cụ thể (đọc DOM / click / nhập liệu / chạy lệnh)...",
    "Bước 3: Kiểm tra kết quả và tổng hợp đầu ra..."
  ],
  "fallback_notes": "Hướng xử lý dự phòng nếu gặp tình huống bất ngờ (CAPTCHA, lỗi trang, đổi giao diện)"
}

CHỈ trả về khối JSON hợp lệ để tôi copy dán vào GlassAgent.

[DÁN SKILL / QUY TRÌNH CỦA AI CŨ VÀO ĐÂY]`;

/** Một Kĩ Năng: tên và nút Chạy; bấm vào tên để xem các bước. */
function Skill({ title, steps, note, open, onOpen, children, form, ...rest }) {
  return (
    <div className="set-item" {...rest}>
      <div className="set-row">
        <button type="button" className="set-open" aria-expanded={open} onClick={onOpen}><span className="set-name">{title}</span><ChevronDown size={15} className="set-chev" /></button>
        {children}
      </div>
      {open && (
        <div className="set-more-body">
          {form}
          <ol>{steps.map((s, i) => <li key={i}>{s.replace(/^Bước \d+: */, '')}</li>)}</ol>
          {note && <p>{note}</p>}
        </div>
      )}
    </div>
  );
}

export function SkillsPage({ title, go, attempt, say, close, onRunPlaybook }) {
  const [list, setList] = useState([]);
  const [counts, setCounts] = useState({ daily: '', schedules: '' });
  const [open, setOpen] = useState('');
  const [json, setJson] = useState('');
  useEffect(() => {
    attempt(async () => setList((await api.listPlaybooks()).playbooks || []));
    attempt(async () => {
      const [daily, sch] = await Promise.all([api.listDailyPlaybooks(), api.listSchedules()]);
      setCounts({ daily: daily.groups.reduce((n, g) => n + g.playbooks.length, 0), schedules: sch.schedules.length || '' });
    });
  }, []);

  const run = (pb) => {
    if (pb.platform !== 'android') { close(); onRunPlaybook(pb); return; }
    attempt(async () => { await api.mobileRunOnPhone(pb.id); say(`Điện thoại đang chạy ${pb.title}.`, true); });
  };
  const remove = (pb) => attempt(async () => setList((await api.deletePlaybook(pb.id)).playbooks || []));
  const copy = () => attempt(async () => {
    await navigator.clipboard.writeText(SKILL_CONVERTER_PROMPT);
    sound.sfx('copy_clip');
    say('Đã copy câu mẫu. Dán vào AI cũ cùng Kĩ Năng của bạn, rồi dán kết quả vào đây.', true);
  });
  const load = () => attempt(async () => {
    let items;
    try {
      items = [JSON.parse(json.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, ''))].flat().filter((x) => x?.title);
    } catch (_) {
      throw new Error('Nội dung dán vào chưa đúng dạng JSON.');
    }
    for (const item of items) {
      const res = await api.savePlaybook({
        title: String(item.title),
        keywords: Array.isArray(item.keywords) ? item.keywords.map(String) : [],
        preferred_mode: item.preferred_mode === 'desktop_vision' ? 'desktop_vision' : 'browser_cdp',
        steps: Array.isArray(item.steps) ? item.steps.map(String) : [],
        fallback_notes: String(item.fallback_notes || ''),
        prompt_template: String(item.prompt_template || item.title),
        source: 'imported',
      });
      setList(res.playbooks || []);
    }
    setJson('');
    say(`Đã thêm ${items.length} Kĩ Năng.`, true);
  });

  return (
    <Page title={title}>
      <Group>
        <Row name="Quy trình có sẵn" value={counts.daily} onClick={() => go('daily')} />
        <Row name="Lịch chạy" value={counts.schedules} onClick={() => go('schedules')} />
        <Row name="MCP" onClick={() => go('mcp')} />
      </Group>
      <Group title="Của bạn" data-testid="my-skills">
        {!list.length && <Empty>Chưa có Kĩ Năng nào.</Empty>}
        {list.map((pb) => (
          <Skill key={pb.id} title={pb.title} steps={pb.steps || []} note={pb.fallback_notes} open={open === pb.id} onOpen={() => setOpen(open === pb.id ? '' : pb.id)}>
            <Small onClick={() => run(pb)}>{pb.platform === 'android' ? 'Chạy trên điện thoại' : 'Chạy'}</Small>
            <More label={`Tùy chọn của ${pb.title}`} items={[['Xóa Kĩ Năng', () => remove(pb), true]]} />
          </Skill>
        ))}
      </Group>
      <Fold title="Nhập từ AI khác">
        <textarea rows={4} aria-label="JSON của Kĩ Năng" placeholder="Dán JSON vào đây" value={json} onChange={(e) => setJson(e.target.value)} />
        <div className="set-line"><Small onClick={copy}>Copy câu mẫu</Small><Small disabled={!json.trim()} onClick={load}>Thêm Kĩ Năng</Small></div>
      </Fold>
    </Page>
  );
}

// Bỏ dấu để gõ "gia vang" vẫn ra "Giá vàng".
const plain = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/\p{M}+/gu, '').replace(/đ/g, 'd');

function Daily({ pb, onRun }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState('');
  function run() {
    const text = detail.trim();
    if (pb.ask && !text) { setOpen(true); return; }
    const cmd = `[Chạy quy trình đã lưu: ${pb.title}]`;
    onRun({ ...pb, run_prompt: text ? `${cmd}\nThông tin người dùng cung cấp: ${text}` : cmd });
  }
  return (
    <Skill
      data-testid={pb.id} title={pb.title} steps={pb.steps} note={pb.fallback_notes} open={open} onOpen={() => setOpen(!open)}
      form={(
        <label>
          {pb.ask || 'Thông tin thêm, nếu có'}
          <input value={detail} placeholder={pb.example ? `Ví dụ: ${pb.example}` : ''} onChange={(e) => setDetail(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) run(); }} />
        </label>
      )}
    >
      <Small onClick={run}>Chạy</Small>
    </Skill>
  );
}

/** 100 việc hằng ngày viết sẵn từng bước (backend/daily_playbooks.py). */
export function DailyPage({ title, back, onBack, attempt, close, onRunPlaybook }) {
  const [groups, setGroups] = useState([]);
  const [active, setActive] = useState(0);
  const [find, setFind] = useState('');
  useEffect(() => { attempt(async () => setGroups((await api.listDailyPlaybooks()).groups || [])); }, []);

  const all = useMemo(() => groups.flatMap((g) => g.playbooks), [groups]);
  const words = plain(find).split(/\s+/).filter(Boolean);
  const list = words.length ? all.filter((pb) => { const text = plain(`${pb.title} ${pb.keywords.join(' ')}`); return words.every((w) => text.includes(w)); }) : groups[active]?.playbooks || [];
  return (
    <Page title={title} back={back} onBack={onBack}>
      <div className="set-line">
        <input className="grow" type="search" placeholder={`Tìm trong ${all.length} quy trình`} value={find} onChange={(e) => setFind(e.target.value)} />
        {!words.length && <select aria-label="Nhóm" value={active} onChange={(e) => setActive(Number(e.target.value))}>{groups.map((g, i) => <option key={g.name} value={i}>{g.name}</option>)}</select>}
      </div>
      {words.length > 0 && !list.length && <Empty>Không có quy trình nào khớp.</Empty>}
      <Group>{list.map((pb) => <Daily key={pb.id} pb={pb} onRun={(x) => { close(); onRunPlaybook(x); }} />)}</Group>
    </Page>
  );
}

const when = (s) => (s.trigger_type === 'daily' ? `Hằng ngày ${s.daily_time}` : s.trigger_type === 'folder_watch' ? `Khi có tệp mới ở ${s.watch_path || 'Downloads'}` : `Mỗi ${s.interval_minutes} phút`);
const NEW_SCHEDULE = { name: '', trigger_type: 'daily', interval_minutes: 60, daily_time: '08:00', watch_path: '', prompt: '' };

export function SchedulesPage({ title, back, onBack, attempt, close }) {
  const [list, setList] = useState(null);
  const [draft, setDraft] = useState(null);
  useEffect(() => { attempt(async () => setList((await api.listSchedules()).schedules || [])); }, []);
  const change = (call) => attempt(async () => setList((await call).schedules || []));
  const set = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  const save = (e) => {
    e.preventDefault();
    attempt(async () => {
      const res = await api.createSchedule({ ...draft, name: draft.name.trim(), prompt: draft.prompt.trim(), watch_path: draft.watch_path.trim(), interval_minutes: Number(draft.interval_minutes) || 60, enabled: true });
      setList(res.schedules || []);
      setDraft(null);
    });
  };
  return (
    <Page title={title} back={back} onBack={onBack} action={!draft && <Main onClick={() => setDraft(NEW_SCHEDULE)}>Thêm lịch</Main>}>
      {draft && (
        <form className="set-form" onSubmit={save}>
          <input autoFocus aria-label="Tên lịch" placeholder="Tên lịch, ví dụ: Tin công nghệ sáng" value={draft.name} onChange={set('name')} />
          <div className="set-line">
            <select className="grow" aria-label="Khi nào chạy" value={draft.trigger_type} onChange={set('trigger_type')}>
              <option value="daily">Hằng ngày</option>
              <option value="interval">Lặp lại theo phút</option>
              <option value="folder_watch">Khi có tệp mới trong thư mục</option>
            </select>
            {draft.trigger_type === 'daily' && <input type="time" aria-label="Giờ chạy" value={draft.daily_time} onChange={set('daily_time')} />}
            {draft.trigger_type === 'interval' && <input type="number" className="num" min={1} max={1440} aria-label="Số phút" value={draft.interval_minutes} onChange={set('interval_minutes')} />}
          </div>
          {draft.trigger_type === 'folder_watch' && <input aria-label="Thư mục" placeholder="Thư mục, để trống là Downloads" value={draft.watch_path} onChange={set('watch_path')} />}
          <textarea rows={3} aria-label="Việc cần làm" placeholder="Việc cần làm" value={draft.prompt} onChange={set('prompt')} />
          <div className="set-line end"><Small onClick={() => setDraft(null)}>Hủy</Small><Main type="submit" disabled={!draft.name.trim() || !draft.prompt.trim()}>Tạo lịch</Main></div>
        </form>
      )}
      {list && !list.length && !draft && <Empty>Chưa có lịch nào.</Empty>}
      <Group>
        {(list || []).map((s) => (
          <Row key={s.id} name={s.name} sub={when(s)}>
            <input type="checkbox" role="switch" className="set-switch" aria-label={`Bật ${s.name}`} checked={Boolean(s.enabled)} onChange={() => change(api.updateSchedule(s.id, { enabled: !s.enabled }))} />
            <More label={`Tùy chọn của ${s.name}`} head={s.prompt} items={[['Chạy ngay', () => attempt(async () => { await api.runScheduleNow(s.id); close(); })], ['Xóa lịch', () => change(api.deleteSchedule(s.id)), true]]} />
          </Row>
        ))}
      </Group>
    </Page>
  );
}

export function McpPage({ title, back, onBack, config, setConfig, attempt, say }) {
  const servers = config.mcp_servers || [];
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState('');
  const save = async (next) => setConfig((await api.saveMcpServers(next)).config);
  const add = (e) => {
    e.preventDefault();
    attempt(async () => {
      await save([...servers, { id: String(Date.now()), name: draft.name.trim(), command: draft.command.trim(), args: draft.args.trim(), enabled: true }]);
      setDraft(null);
    });
  };
  const test = async (s) => {
    setBusy(s.id);
    await attempt(async () => { const res = await api.testMcpServer(s); say(res.ok ? `${s.name} sẵn sàng, có ${res.tools_count} công cụ.` : `${s.name}: ${res.error}`, res.ok); });
    setBusy('');
  };
  const set = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  return (
    <Page title={title} back={back} onBack={onBack} action={!draft && <Main onClick={() => setDraft({ name: '', command: 'npx', args: '-y @modelcontextprotocol/server-filesystem C:\\Users' })}>Thêm MCP</Main>}>
      {draft && (
        <form className="set-form" onSubmit={add}>
          <div className="set-line"><input className="grow" autoFocus aria-label="Tên" placeholder="Tên" value={draft.name} onChange={set('name')} /><input aria-label="Lệnh" placeholder="Lệnh" value={draft.command} onChange={set('command')} /></div>
          <input aria-label="Tham số" placeholder="Tham số" value={draft.args} onChange={set('args')} />
          <div className="set-line end"><Small onClick={() => setDraft(null)}>Hủy</Small><Main type="submit" disabled={!draft.name.trim() || !draft.command.trim()}>Lưu MCP</Main></div>
        </form>
      )}
      {!servers.length && !draft && <Empty>Chưa nối MCP nào.</Empty>}
      <Group>
        {servers.map((s) => (
          <Row key={s.id} name={s.name} value={busy === s.id ? 'Đang thử...' : ''}>
            <More label={`Tùy chọn của ${s.name}`} head={`${s.command} ${s.args}`} items={[['Thử kết nối', () => test(s)], ['Xóa', () => attempt(() => save(servers.filter((x) => x.id !== s.id))), true]]} />
          </Row>
        ))}
      </Group>
    </Page>
  );
}

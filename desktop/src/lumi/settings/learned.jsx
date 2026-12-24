import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../services/api';
import { Choice, Empty, Fold, Group, Main, More, Page, Row, Small, Toggle } from './parts';

/** Thói quen câu lệnh Lumi đã học từ thẻ hỏi lại. Chỉ nằm trong máy này. */
function Habits({ attempt }) {
  const [rows, setRows] = useState(null);
  const [gone, setGone] = useState(null); // dòng vừa xóa, để hoàn tác
  const [asking, setAsking] = useState(false);
  const run = (job, left = null) => attempt(async () => { setRows((await job()).habits); setGone(left); setAsking(false); });
  useEffect(() => { run(api.listHabits); }, []);
  return (
    <Group title="Câu lệnh" data-testid="lumi-habits" side={rows?.length > 0 && !asking && <Small onClick={() => setAsking(true)}>Xóa tất cả</Small>}>
      {asking && (
        <div className="set-row">
          <span className="set-name">Xóa cả {rows.length} câu? Việc này không hoàn tác được.</span>
          <Small onClick={() => setAsking(false)}>Giữ lại</Small><Small danger onClick={() => run(api.clearHabits)}>Xóa hết</Small>
        </div>
      )}
      {rows && !rows.length && <Empty>Chưa có câu nào.</Empty>}
      {rows?.map((r) => (
        <Row key={r.said} role="group" aria-label={r.said} name={`“${r.said}”`} sub={r.name} value={`${r.count} lần`}>
          <Small aria-label={`Xóa thói quen ${r.said}`} onClick={() => run(() => api.forgetHabit(r.said), r)}>Xóa</Small>
        </Row>
      ))}
      {gone && <div className="set-row" role="status"><span className="set-name">Đã xóa “{gone.said}”.</span><Small onClick={() => run(() => api.restoreHabit(gone))}>Hoàn tác</Small></div>}
    </Group>
  );
}

const KINDS = [['preference', 'Sở thích'], ['site_note', 'Trang web'], ['fact', 'Về bạn']];

function Backup({ attempt, say, onImported }) {
  const [withKeys, setWithKeys] = useState(false);
  const [withChats, setWithChats] = useState(true);
  const picker = useRef(null);

  const save = () => attempt(async () => {
    const res = await api.exportBackup(withKeys, withChats);
    const payload = res?.backup || res;
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `glassagent-backup-${new Date().toLocaleDateString('sv').replaceAll('-', '')}.json`;
    a.click();
    URL.revokeObjectURL(url);
    say(`Đã xuất ${withKeys ? 'kèm API Key, đừng chia sẻ tệp này' : 'không kèm API Key'}.`, true);
  });
  const restore = (file) => file && attempt(async () => {
    let parsed;
    try { parsed = JSON.parse(await file.text()); } catch (_) { throw new Error('Tệp này không phải bản sao lưu của GlassAgent.'); }
    const s = (await api.importBackup(parsed, true, false))?.summary || {};
    const parts = [[s.memories, 'ghi nhớ'], [s.playbooks, 'Kĩ Năng'], [s.schedules, 'lịch'], [s.sessions, 'cuộc trò chuyện'], [s.keys, 'API Key']].filter(([n]) => n).map(([n, name]) => `${n} ${name}`);
    say(`Đã nhập ${parts.join(', ') || 'cài đặt'}.${s.skipped_dangerous ? ' Quyền tự chạy lệnh và MCP trong tệp đã được bỏ qua cho an toàn.' : ''}`, true);
    await onImported();
  });
  return (
    <Fold title="Sao lưu và khôi phục">
      <Toggle name="Kèm các cuộc trò chuyện" checked={withChats} onChange={setWithChats} />
      <Toggle name="Kèm API Key" sub={withKeys && 'Ai có tệp này đều dùng được key của bạn.'} checked={withKeys} onChange={setWithKeys} />
      <div className="set-line"><Small onClick={save}>Xuất ra tệp</Small><Small onClick={() => picker.current.click()}>Nhập từ tệp</Small></div>
      <input ref={picker} type="file" hidden accept=".json,application/json" onChange={(e) => { restore(e.target.files[0]); e.target.value = ''; }} />
    </Fold>
  );
}

export function LearnedPage({ title, setConfig, attempt, say }) {
  const [list, setList] = useState(null);
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState('preference');
  const [text, setText] = useState('');
  const load = () => attempt(async () => setList((await api.listMemories()).memories || []));
  useEffect(() => { load(); }, []);
  const add = (e) => {
    e.preventDefault();
    attempt(async () => { setList((await api.addMemory(kind, text.trim())).memories || []); setText(''); setAdding(false); });
  };
  const remove = (m) => attempt(async () => setList((await api.deleteMemory(m.id)).memories || []));
  return (
    <Page title={title} action={!adding && <Main onClick={() => setAdding(true)}>Thêm ghi nhớ</Main>}>
      {adding && (
        <form className="set-form" onSubmit={add}>
          <Choice label="Loại ghi nhớ" showLabel={false} items={KINDS} value={kind} onPick={setKind} />
          <input autoFocus aria-label="Điều cần nhớ" placeholder="Ví dụ: tóm tắt tin thành 5 dòng kèm link" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="set-line end"><Small onClick={() => setAdding(false)}>Hủy</Small><Main type="submit" disabled={!text.trim()}>Lưu ghi nhớ</Main></div>
        </form>
      )}
      <Group title="Ghi nhớ">
        {list && !list.length && <Empty>Chưa có ghi nhớ nào.</Empty>}
        {(list || []).map((m) => (
          <Row key={m.id} name={m.content} value={(KINDS.find(([id]) => id === m.category) || KINDS[0])[1]}><More label={`Tùy chọn của ${m.content}`} items={[['Xóa ghi nhớ', () => remove(m), true]]} /></Row>
        ))}
      </Group>
      <Habits attempt={attempt} />
      <Backup attempt={attempt} say={say} onImported={async () => { setConfig(await api.getConfig()); await load(); }} />
    </Page>
  );
}

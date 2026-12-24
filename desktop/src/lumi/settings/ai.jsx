import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { AUTO_MODELS, modelName } from '../../services/models';
import { Choice, Empty, Field, Fold, Group, Main, More, Page, Row, Small, Toggle } from './parts';

const PROVIDERS = [
  ['gemini', 'Gemini'], ['groq', 'Groq'], ['anthropic', 'Claude'], ['openai', 'OpenAI'], ['deepseek', 'DeepSeek'], ['mistral', 'Mistral'],
  ['openrouter', 'OpenRouter'], ['cloudflare', 'Cloudflare'], ['pollinations', 'Pollinations'], ['aihorde', 'AI Horde'],
];
const nameOf = (id) => PROVIDERS.find(([p]) => p === id)?.[1] || id;
const isFree = (config, provider, model) => {
  if (config.providers?.[provider]?.free_models?.includes(model)) return true;
  return provider === 'openrouter' && /:free|\/free$/.test(String(model).toLowerCase());
};

const ROLES = [
  ['chat', 'Trò chuyện'], ['search', 'Tìm kiếm'], ['thinking', 'Suy nghĩ'], ['image_gen', 'Tạo ảnh'],
  ['coder', 'Code'], ['coordinator', 'Agent'], ['vision', 'Nhìn màn hình'],
];
const FALLBACK = { coordinator: { provider: 'groq', model: AUTO_MODELS.groq }, vision: { provider: 'gemini', model: AUTO_MODELS.gemini } };
const roleOf = (roles, key) => roles?.[key] || FALLBACK[key] || roles?.chat || roles?.coordinator || FALLBACK.coordinator;

const draws = (m) => /image|imagen|flux|dall-e|stable|sdxl|deliberate|dreamshaper|majicmix|turbo/i.test(m);
const talks = (m) => !draws(m) && !/embed|whisper|tts|audio|guard|transcribe|realtime/i.test(m);

/** Model của mọi hãng dùng được ngay (có key hoặc không cần key), model hợp với việc đó đứng trước. */
function ModelOptions({ config, role, now, freeOnly }) {
  const fits = role === 'image_gen' ? draws : talks;
  return PROVIDERS.map(([id, name]) => {
    const p = config.providers?.[id];
    const usable = p && (p.no_key_required || p.keys?.some((k) => k.enabled));
    const all = usable ? p.cached_models.filter((m) => !freeOnly || isFree(config, id, m)) : [];
    const list = [...all.filter(fits), ...all.filter((m) => !fits(m))];
    if (usable && AUTO_MODELS[id] && role !== 'image_gen') list.unshift(AUTO_MODELS[id]);
    if (now.provider === id && now.model && !list.includes(now.model)) list.unshift(now.model);
    return list.length > 0 && (
      <optgroup key={id} label={name}>
        {list.map((m) => <option key={m} value={`${id}|${m}`}>{modelName(m)}{isFree(config, id, m) ? ' (miễn phí)' : ''}</option>)}
      </optgroup>
    );
  });
}

const split = (value) => { const at = value.indexOf('|'); return { provider: value.slice(0, at), model: value.slice(at + 1) }; };

/** Thử một model và tải lại danh sách model của một hãng. */
function TryModel({ config, setConfig, attempt, say }) {
  const usable = PROVIDERS.filter(([id]) => config.providers?.[id]?.no_key_required || config.providers?.[id]?.keys?.length);
  const [picked, setPicked] = useState('');
  const [busy, setBusy] = useState('');
  const provider = usable.some(([id]) => id === picked) ? picked : usable[0][0];
  const p = config.providers[provider];
  const [chosen, setChosen] = useState('');
  const models = p.cached_models || [];
  const model = models.includes(chosen) ? chosen : models.includes(p.tested_model) ? p.tested_model : models[0] || '';

  const run = async (name, job) => { setBusy(name); await attempt(job); setBusy(''); };
  const test = () => run('test', async () => {
    const res = await api.testConnection(provider, null, null, model || null);
    setConfig(await api.getConfig());
    if (res.ok) say(`${res.model_tested || nameOf(provider)} trả lời sau ${res.latency_ms} ms.${res.warning ? ` ${res.warning}` : ''}`, true);
    else say(res.error);
  });
  const reload = () => run('load', async () => {
    const res = await api.fetchModels(provider);
    if (!res.ok) { say(res.error || 'Không tải được danh sách model.'); return; }
    setConfig(await api.getConfig());
    say(`${nameOf(provider)} có ${res.count} model.`, true);
  });
  return (
    <>
      <div className="set-line">
        <select aria-label="Hãng" value={provider} onChange={(e) => setPicked(e.target.value)}>{usable.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
        <select aria-label="Model cần thử" className="grow" value={model} onChange={(e) => setChosen(e.target.value)}>{models.map((m) => <option key={m}>{m}</option>)}</select>
      </div>
      <div className="set-line">
        <Small disabled={Boolean(busy)} onClick={test}>{busy === 'test' ? 'Đang thử...' : 'Thử model'}</Small>
        <Small disabled={Boolean(busy)} onClick={reload}>{busy === 'load' ? 'Đang tải...' : 'Tải lại danh sách'}</Small>
      </div>
    </>
  );
}

export function ModelPage({ title, ...ctx }) {
  const { config, setConfig, patch, attempt } = ctx;
  const [freeOnly, setFreeOnly] = useState(false);
  const pick = (role, value) => attempt(async () => setConfig((await api.updateRoles({ [role]: split(value) })).config));
  return (
    <Page title={title}>
      <Group>
        {ROLES.map(([key, name]) => {
          const now = roleOf(config.model_roles, key);
          return (
            <label className="set-row" key={key}>
              <span className="set-name">{name}</span>
              <select className="plain" value={`${now.provider}|${now.model}`} onChange={(e) => pick(key, e.target.value)}>
                <ModelOptions config={config} role={key} now={now} freeOnly={freeOnly} />
              </select>
            </label>
          );
        })}
      </Group>
      <Group>
        <Toggle name="Chỉ hiện model miễn phí" checked={freeOnly} onChange={setFreeOnly} />
        <Choice label="Cách trả lời" items={[['fast', 'Nhanh'], ['thorough', 'Xem kĩ'], ['careful', 'Cẩn trọng']]} value={config.settings.ai_profile || 'thorough'} onPick={(ai_profile) => patch({ ai_profile })} />
      </Group>
      <Fold title="Thử model"><TryModel {...ctx} /></Fold>
    </Page>
  );
}

/** Màu và chữ trạng thái của một key. Chữ chỉ hiện khi cần người dùng làm gì đó. */
function keyState(k) {
  if (!k.enabled) return ['off', 'Đang tắt'];
  if (k.status === 'ok') return ['ok', k.last_latency_ms ? `${k.last_latency_ms} ms` : ''];
  if (k.status === 'quota_exceeded') return ['wait', 'Hết lượt'];
  if (!k.status || k.status === 'untested') return ['off', ''];
  return ['bad', 'Key lỗi'];
}

function AddKey({ setConfig, attempt, onDone }) {
  const [provider, setProvider] = useState('gemini');
  const [label, setLabel] = useState('');
  const [key, setKey] = useState('');
  const save = (e) => {
    e.preventDefault();
    attempt(async () => { setConfig((await api.addKey(provider, label, key)).config); onDone(); });
  };
  return (
    <form className="set-form" onSubmit={save}>
      <div className="set-line">
        <select aria-label="Hãng" value={provider} onChange={(e) => setProvider(e.target.value)}>{PROVIDERS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
        <input className="grow" aria-label="Tên key" placeholder="Tên, ví dụ: Key chính" value={label} onChange={(e) => setLabel(e.target.value)} />
      </div>
      <input type="password" autoComplete="off" autoFocus aria-label="API Key" placeholder={provider === 'cloudflare' ? 'ACCOUNT_ID:API_TOKEN' : 'Dán API Key'} value={key} onChange={(e) => setKey(e.target.value)} />
      <div className="set-line end">
        <Small onClick={onDone}>Hủy</Small>
        <Main type="submit" disabled={!key.trim()}>Lưu key</Main>
      </div>
    </form>
  );
}

export function KeysPage({ title, go, ...ctx }) {
  const { config, setConfig, attempt, say } = ctx;
  const keys = PROVIDERS.flatMap(([provider]) => (config.providers?.[provider]?.keys || []).map((k) => ({ ...k, provider })));
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState('');

  const test = async (k) => {
    setBusy(k.id);
    await attempt(async () => {
      const res = await api.testConnection(k.provider, k.id, null, config.providers[k.provider].tested_model || null);
      setConfig(await api.getConfig());
      say(res.ok ? `${k.label}: kết nối tốt, ${res.latency_ms} ms.` : `${k.label}: ${res.error}`, res.ok);
    });
    setBusy('');
  };
  const models = async (k) => {
    setBusy(k.id);
    await attempt(async () => {
      const res = await api.fetchModels(k.provider, k.id);
      if (!res.ok) { say(res.error || 'Không tải được danh sách model.'); return; }
      setConfig(await api.getConfig());
      say(`${nameOf(k.provider)} có ${res.count} model.`, true);
    });
    setBusy('');
  };
  const enable = (k) => attempt(async () => setConfig((await api.patchKey(k.provider, k.id, { enabled: !k.enabled })).config));
  const remove = (k) => attempt(async () => setConfig((await api.deleteKey(k.provider, k.id)).config));

  return (
    <Page title={title} action={!adding && <Main onClick={() => setAdding(true)}>Thêm key</Main>}>
      {adding && <AddKey setConfig={setConfig} attempt={attempt} onDone={() => setAdding(false)} />}
      <Group data-testid="key-list">
        {!keys.length && !adding && <Empty>Chưa có key nào.</Empty>}
        {keys.map((k) => {
          const [tone, text] = keyState(k);
          const name = nameOf(k.provider);
          return (
            <Row
              key={`${k.provider}:${k.id}`} dot={tone} name={k.label || name} note={(k.label || name).toLowerCase().includes(name.toLowerCase()) ? '' : name}
              sub={tone === 'bad' ? k.last_error : ''} value={busy === k.id ? 'Đang thử...' : text}
            >
              <More
                label={`Tùy chọn của ${k.label || name}`} head={k.masked_key}
                items={[['Thử kết nối', () => test(k)], ['Tải lại model', () => models(k)], [k.enabled ? 'Tắt key' : 'Bật key', () => enable(k)], ['Xóa key', () => remove(k), true]]}
              />
            </Row>
          );
        })}
      </Group>
      <Group>
        <Row name="Chế độ Key API" value={config.settings.key_roles_enabled ? 'Bật' : 'Tắt'} onClick={() => go('keyroles')} />
      </Group>
    </Page>
  );
}

// Phải khớp với backend/key_roles.py TEXT_PROVIDERS (thứ tự quyết định Sub-Agent 1, 2, 3...)
const TEXT_PROVIDERS = ['gemini', 'groq', 'openrouter', 'mistral', 'deepseek', 'cloudflare', 'openai', 'anthropic'];
const SLOT_COUNT = 5;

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
  const rows = slots.map((s, i) => ({ ...s, auto: !chosen[i], active: chosen[i] || free.shift() || null }));
  return { slots, rows, reserves: free };
}

const Rpm = ({ value, onSave, label }) => (
  <Field
    type="number" min="0" className="num" aria-label={label} title={label} placeholder="Không giới hạn" value={value || ''}
    onSave={(text) => onSave(Math.max(0, Math.min(10000, Math.floor(Number(text) || 0))))}
  />
);

export function KeyRolesPage({ title, back, onBack, config, patch }) {
  const { settings } = config;
  const enabled = Boolean(settings.key_roles_enabled);
  const keys = TEXT_PROVIDERS.flatMap((provider) => (config.providers?.[provider]?.keys || [])
    .filter((k) => k.enabled && k.masked_key).map((k) => ({ ref: `${provider}:${k.id}`, provider, ...k })));
  const coord = keys.find((k) => k.ref === settings.coordinator_key) || null;
  const { slots, rows, reserves } = assignSlots(settings, keys, settings.coordinator_key || '');
  const saveSlot = (i, change) => patch({ subagents: slots.map((s, j) => (j === i ? { ...s, ...change } : s)) });
  const label = (k) => k.label || nameOf(k.provider);

  return (
    <Page title={title} back={back} onBack={onBack}>
      <Group>
        {/* Chưa chọn key Điều phối thì lấy key đầu tiên cho tiện. */}
        <Toggle name="Chia việc cho nhiều key" data-testid="key-roles" checked={enabled} disabled={!keys.length && !enabled} onChange={(on) => patch({ key_roles_enabled: on, ...(on && !coord && keys.length ? { coordinator_key: keys[0].ref } : null) })} />
        <Toggle name="Đổi key khi lỗi hoặc hết lượt" checked={settings.auto_rotate_until_done !== false} onChange={(on) => patch({ auto_rotate_until_done: on })} />
        <Toggle name="Tạm dừng khi mọi key hết lượt" checked={Boolean(settings.auto_pause_on_quota)} onChange={(on) => patch({ auto_pause_on_quota: on })} />
      </Group>
      {!keys.length && <Empty>Chưa có key nào đang bật.</Empty>}
      {enabled && keys.length > 0 && (
        <>
          <Group title="Điều phối" side={<span>Lần gọi mỗi phút</span>}>
            <div className="set-line">
              <select className="grow" aria-label="Key Điều phối" value={coord ? coord.ref : ''} onChange={(e) => patch({ coordinator_key: e.target.value })}>
                {!coord && <option value="">Chọn key</option>}
                {keys.map((k) => <option key={k.ref} value={k.ref}>{label(k)} ({nameOf(k.provider)})</option>)}
              </select>
              <Rpm label="Số lần gọi mỗi phút của Điều phối" value={settings.coordinator_rpm} onSave={(rpm) => patch({ coordinator_rpm: rpm })} />
            </div>
          </Group>
          <Group title="Sub-Agent" side={<span>Lần gọi mỗi phút</span>}>
            {rows.map((r, i) => (
              <div className="set-line" key={i} data-testid={`subagent-${i + 1}`}>
                <select className="grow" aria-label={`Key của Sub-Agent ${i + 1}`} value={r.auto ? '' : r.key} onChange={(e) => saveSlot(i, { key: e.target.value, model: '' })}>
                  <option value="">{r.auto && r.active ? `Tự động: ${label(r.active)}` : 'Tự động'}</option>
                  {keys.filter((k) => k.ref !== settings.coordinator_key && !rows.some((o, j) => j !== i && !o.auto && o.key === k.ref))
                    .map((k) => <option key={k.ref} value={k.ref}>{label(k)} ({nameOf(k.provider)})</option>)}
                </select>
                <select className="grow" aria-label={`Model của Sub-Agent ${i + 1}`} disabled={r.auto} value={r.auto ? '' : r.model} onChange={(e) => saveSlot(i, { model: e.target.value })}>
                  <option value="">Model tự động</option>
                  {!r.auto && [...new Set([r.model, ...(config.providers[r.active.provider].cached_models || [])])].filter(Boolean).map((m) => <option key={m}>{m}</option>)}
                </select>
                <Rpm label={`Số lần gọi mỗi phút của Sub-Agent ${i + 1}`} value={r.rpm} onSave={(rpm) => saveSlot(i, { rpm })} />
              </div>
            ))}
          </Group>
          {reserves.length > 0 && (
            <Group title="Key dự phòng">
              <div className="set-row">
                <span className="set-name">{reserves.length} key, mỗi key</span>
                <Rpm label="Số lần gọi mỗi phút của mỗi key dự phòng" value={settings.reserve_rpm} onSave={(rpm) => patch({ reserve_rpm: rpm })} />
              </div>
            </Group>
          )}
        </>
      )}
    </Page>
  );
}

function UsageKey({ k, onTier }) {
  const [open, setOpen] = useState(false);
  const used = k.models.filter((m) => m.total > 0);
  const tone = k.status === 'quota_exceeded' ? 'wait' : k.enabled ? 'ok' : 'off';
  return (
    <div className="set-item">
      <button type="button" className="set-row" aria-expanded={open} onClick={() => setOpen(!open)}>
        <i className={`set-dot ${tone}`} />
        <span className="set-name">{k.key_id === 'no_key_free' ? nameOf(k.provider) : k.label}</span>
        <span className="set-value">{k.status === 'quota_exceeded' ? 'Hết lượt' : `${k.today_total} lượt hôm nay`}</span>
      </button>
      {open && (
        <div className="set-more-body">
          <p>Tổng {k.total}, miễn phí {k.free}, trả phí {k.paid}</p>
          {used.map((m) => <p key={m.model}><span>{m.model}</span><span>{m.total}</span></p>)}
          {k.key_id !== 'no_key_free' && (
            <Choice label="Loại key" items={[['auto', 'Theo model'], ['free', 'Miễn phí'], ['paid', 'Trả phí']]} value={k.billing_tier || 'auto'} onPick={(tier) => onTier(k, tier)} />
          )}
        </div>
      )}
    </div>
  );
}

export function UsagePage({ title, setConfig, attempt }) {
  const [data, setData] = useState(null);
  const [kind, setKind] = useState('all');
  const load = () => attempt(async () => { const res = await api.getUsage(); if (res?.ok) setData(res); });
  useEffect(() => { load(); }, []);

  const reset = () => attempt(async () => { const res = await api.resetUsage(); if (res?.ok) setData(res); });
  const tier = (k, billing_tier) => attempt(async () => {
    const res = await api.patchKey(k.provider, k.key_id, { billing_tier });
    if (res?.config) setConfig(res.config);
    await load();
  });
  if (!data) return <Page title={title} />;
  const sum = data.summary;
  const days = data.last_7_days || [];
  const top = Math.max(1, ...days.map((d) => d.total));
  const models = data.models.filter((m) => m.total > 0 && (kind === 'all' || m.is_free === (kind === 'free')));
  return (
    <Page title={title} action={<More label="Tùy chọn hạn mức" items={[['Làm mới', load], ['Đặt lại bộ đếm', reset, true]]} />}>
      <div className="set-figures">
        <div><b>{sum.today_calls_all_keys}</b>lượt hôm nay</div>
        <div><b>{sum.total_calls_all_keys}</b>tổng số lượt</div>
        <div><b>{sum.total_paid_all_keys}</b>lượt trả phí</div>
      </div>
      <div className="set-days" role="img" aria-label={`7 ngày gần nhất: ${days.map((d) => `${d.label} ${d.total} lượt`).join(', ')}`}>
        {days.map((d) => (
          <div key={d.date} title={`${d.label}: ${d.free} miễn phí, ${d.paid} trả phí`}>
            <span><i className="paid" style={{ height: `${(d.paid / top) * 100}%` }} /><i style={{ height: `${(d.free / top) * 100}%` }} /></span>
            <small>{d.label}</small>
          </div>
        ))}
      </div>
      <Group title="Theo key">{data.keys.map((k) => <UsageKey key={`${k.provider}:${k.key_id}`} k={k} onTier={tier} />)}</Group>
      <Fold title="Theo model">
        <Choice label="Loại model" showLabel={false} items={[['all', 'Tất cả'], ['free', 'Miễn phí'], ['paid', 'Trả phí']]} value={kind} onPick={setKind} />
        {!models.length && <Empty>Chưa có lượt nào.</Empty>}
        {models.slice(0, 60).map((m) => <Row key={`${m.provider}/${m.model}`} name={m.model} note={nameOf(m.provider)} value={`${m.total} lượt`} />)}
      </Fold>
    </Page>
  );
}

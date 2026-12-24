import React, { useEffect, useState } from 'react';
import { api } from '../services/api';

/** Lumi vừa làm xong một việc nhiều bước: hỏi có muốn lưu thành Kĩ Năng không. Đã trả lời hoặc để quá ba ngày thì không hỏi nữa. */
export default function SkillOffer({ id, say }) {
  const [skill, setSkill] = useState(null);
  useEffect(() => { api.getSkill(id).then((r) => setSkill(r.skill)).catch(() => {}); }, [id]);
  const answer = async (job) => {
    try { await job(); } catch (err) { say(err.message); return false; }
    return true;
  };
  if (!skill) return null;
  if (!skill.draft) return <p className="skill-kept">Đã lưu Kĩ Năng</p>;
  return (
    <div className="skill-offer" data-testid="skill-offer" role="group" aria-label="Lưu thành Kĩ Năng">
      <p>Lưu {skill.steps.length} bước này thành Kĩ Năng?</p>
      <button type="button" className="main" onClick={async () => { if (await answer(() => api.updateSkill(id, { keep: true }))) setSkill({ ...skill, draft: false }); }}>Lưu</button>
      <button type="button" onClick={async () => { if (await answer(() => api.deleteSkill(id))) setSkill(null); }}>Thôi</button>
    </div>
  );
}

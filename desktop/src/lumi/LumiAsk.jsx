import React from 'react';
import Lumi from './Lumi';

const cap = (s) => s[0].toUpperCase() + s.slice(1);

/** Lumi hỏi lại trước khi chạy một lệnh nhanh dễ nhầm. `approval.others` là tên tối đa hai lệnh gần nghĩa khác. */
export default function LumiAsk({ approval, onDecide, light, size = 44 }) {
  return (
    <div className="lumi-ask" data-testid="lumi-ask" role="group" aria-label="Lumi hỏi lại">
      {size > 0 && <Lumi size={size} mood="ask" light={light} />}
      <div className="lumi-ask-body">
        <p>{approval.description}</p>
        <div>
          <button type="button" className="main" onClick={() => onDecide('allow_once')}>Chạy ngay</button>
          {approval.others.map((name, i) => (
            <button type="button" key={name} title={cap(name)} onClick={() => onDecide(`other_${i + 1}`)}>{cap(name)}</button>
          ))}
          <button type="button" onClick={() => onDecide('ai')}>Để AI xử lý</button>
          <button type="button" className="quiet" onClick={() => onDecide('deny')}>Hủy</button>
        </div>
      </div>
    </div>
  );
}

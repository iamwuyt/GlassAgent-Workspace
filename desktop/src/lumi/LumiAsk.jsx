import React, { useEffect, useState } from 'react';

const cap = (s) => s[0].toUpperCase() + s.slice(1);

/**
 * Lumi chờ trả lời trước khi làm. Có `approval.others` thì là hỏi lại một lệnh nhanh dễ nhầm, kèm tên tối đa hai lệnh gần nghĩa;
 * không có thì là xin phép, và câu mô tả luôn ghi đủ việc sắp làm.
 */
export default function LumiAsk({ approval, onDecide }) {
  const [more, setMore] = useState(false);
  const { description, others } = approval;
  useEffect(() => { setMore(false); }, [description]);
  const button = (text, decision, className) => <button type="button" key={decision} className={className} title={text} onClick={() => onDecide(decision)}>{text}</button>;
  return (
    <div className="lumi-ask" data-testid="lumi-ask" role="group" aria-label={others ? 'Lumi hỏi lại' : 'Lumi xin phép'}>
      {!others && <small>Lumi xin phép</small>}
      <p>{description || 'Thao tác này cần bạn xác nhận.'}</p>
      <div>
        {button(others ? 'Chạy ngay' : 'Cho phép', 'allow_once', 'main')}
        {others && !more && <button type="button" onClick={() => setMore(true)}>Ý khác</button>}
        {others && more && others.map((name, i) => button(cap(name), `other_${i + 1}`))}
        {others && more && button('Để AI xử lý', 'ai')}
        {!others && approval.can_always !== false && button('Luôn phép', 'allow_always')}
        {button(others ? 'Hủy' : 'Từ chối', 'deny')}
      </div>
    </div>
  );
}

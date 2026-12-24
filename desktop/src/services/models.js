// Lumi tự đổi giữa các model Gemini để key miễn phí không bị ngắt quãng (backend/gemini_quota.py).
export const GEMINI_AUTO = 'gemini-auto';
export const modelName = (m) => (m === GEMINI_AUTO ? 'Tự xoay model' : m);

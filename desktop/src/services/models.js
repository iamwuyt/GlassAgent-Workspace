// Lumi tự đổi giữa các model để key miễn phí không bị ngắt quãng (backend/model_quota.py).
export const AUTO_MODELS = { gemini: 'gemini-auto', groq: 'groq-auto', openrouter: 'openrouter-auto' };
const AUTO_IDS = new Set(Object.values(AUTO_MODELS));
export const modelName = (m) => (AUTO_IDS.has(m) ? 'Tự xoay model' : m);

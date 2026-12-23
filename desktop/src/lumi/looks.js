import { useEffect, useState } from 'react';

/** Ba màu giao diện của Lumi. `light` quyết định màu chữ và màu mắt. */
export const LUMI_LOOKS = [
  { id: 'light', name: 'Sáng', desc: 'Thẻ trắng, chữ đậm' },
  { id: 'liquid', name: 'Kính lỏng', desc: 'Thẻ trong, thấy hình nền' },
  { id: 'dark', name: 'Tối', desc: 'Thẻ đen, chữ trắng' },
];

const CDN = 'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/';

/** Hình nền. `ink` là màu chữ đọc được trên nền đó: light = nền sáng, chữ tối. */
export const LUMI_WALLPAPERS = [
  { id: 'white', name: 'Trắng', light: true, css: '#ffffff' },
  { id: 'black', name: 'Đen', light: false, css: '#000000' },
  { id: 'peach', name: 'Đào', light: true, css: 'radial-gradient(circle at 20% 20%, #fed7aa, transparent 55%), linear-gradient(155deg, #fff7ed, #e0f2fe)' },
  { id: 'mist', name: 'Sương', light: true, css: 'radial-gradient(circle at 75% 22%, #fde68a, transparent 50%), linear-gradient(150deg, #f0f9ff, #ffedd5)' },
  { id: 'blue', name: 'Chiều xanh', light: false, css: 'radial-gradient(circle at 18% 18%, rgba(251,146,60,.75), transparent 48%), linear-gradient(160deg, #1e3a8a, #312e81, #7c2d12)' },
  { id: 'amber', name: 'Hổ phách', light: false, css: 'radial-gradient(circle at 78% 18%, rgba(253,186,116,.72), transparent 46%), linear-gradient(155deg, #3b82f6, #6366f1, #ea580c)' },
  { id: 'sunset', name: 'Hoàng hôn', light: false, css: 'radial-gradient(circle at 26% 24%, rgba(249,115,22,.85), transparent 48%), linear-gradient(165deg, #431407, #1e1b4b, #090d16)' },
  { id: 'tea', name: 'Trà ấm', light: false, css: 'radial-gradient(circle at 72% 24%, rgba(244,63,94,.52), transparent 48%), linear-gradient(160deg, #1f1218, #2e1509, #0f172a)' },
  { id: 'lumen', name: 'Đêm LŪMEN', light: false, css: 'radial-gradient(circle at 50% 82%, rgba(249,115,22,.42), transparent 48%), linear-gradient(180deg, #05070c, #0f172a, #1c1010)' },
  { id: 'obsidian', name: 'Obsidian', light: false, css: 'radial-gradient(circle at 80% 16%, rgba(56,189,248,.22), transparent 44%), linear-gradient(180deg, #020307, #090b10)' },
  { id: 'v_classic', name: 'Video hồ hoàng hôn', light: false, css: 'linear-gradient(180deg, #1b2a4a, #3d4d6e, #a67458, #1c283e)', video: 'classic', url: `${CDN}hf_20260826_124724_bc041163-d651-425f-aea3-2acc1efc2c96.mp4` },
  { id: 'v_terranova', name: 'Video Terranova', light: true, css: 'linear-gradient(180deg, #eef4fc, #f8fafc, #e2ebf7)', video: 'terranova', url: `${CDN}hf_20260816_125506_3a597378-ec85-4ebd-bd22-03b45508ac62.mp4` },
  { id: 'v_consentinel', name: 'Video ConSentinel', light: false, css: 'linear-gradient(180deg, #130b24, #24123d, #0e172a)', video: 'consentinel', url: `${CDN}hf_20260912_105953_21ad8049-9088-4a00-bad3-aee6b5575a2b.mp4` },
  { id: 'v_equilibrium', name: 'Video Equilibrium', light: false, css: 'linear-gradient(180deg, #07131a, #0d2230, #09111e)', video: 'equilibrium', url: `${CDN}hf_20260511_230229_7c9bc431-46cf-489a-948d-e8144d8eb5d4.mp4` },
  { id: 'v_lumen', name: 'Video LŪMEN', light: false, css: 'linear-gradient(180deg, #060a14, #0f172a, #111827)', video: 'lumen', url: `${CDN}hf_20260813_115057_94c3699b-0fd1-4124-bcf3-3626bb8c1f77.mp4` },
];

export const wallpaperOf = (id) => LUMI_WALLPAPERS.find((w) => w.id === id) || LUMI_WALLPAPERS[0];

/** Hình nền tự đổi theo khung giờ và theo chế độ làm việc (bảng theo chế độ giống bản Android). */
const BY_TIME = { morning: 'peach', afternoon: 'blue', evening: 'sunset', night: 'lumen' };
const BY_MODE = { chat: 'v_classic', image_gen: 'v_consentinel', agent: 'v_lumen', web_builder: 'v_equilibrium', code_studio: 'v_equilibrium' };

export const WALLPAPER_AUTO = [
  { id: 'off', name: 'Tự chọn', desc: 'Giữ nguyên hình bạn chọn' },
  { id: 'time', name: 'Theo giờ', desc: 'Sáng, chiều, tối và đêm' },
  { id: 'mode', name: 'Theo chế độ', desc: 'Mỗi chế độ một hình nền' },
];

export const LUMI_EYES = [
  { id: 'auto', name: 'Tự động', desc: 'Theo nền sáng hoặc tối' },
  { id: 'white', name: 'Trắng', desc: 'Luôn là mắt trắng' },
  { id: 'black', name: 'Đen', desc: 'Luôn là mắt đen' },
];

const oneOf = (list, id) => (list.some((x) => x.id === id) ? id : list[0].id);

export function lumiSettings(settings = {}, { slot = 'morning', mode = 'chat' } = {}) {
  const look = oneOf(LUMI_LOOKS, settings.lumi_look);
  const auto = oneOf(WALLPAPER_AUTO, settings.lumi_wallpaper_auto);
  const wallpaper = wallpaperOf(auto === 'time' ? BY_TIME[slot] : auto === 'mode' ? BY_MODE[mode] : settings.lumi_wallpaper);
  // Kính lỏng để lộ hình nền nên chữ phải theo hình nền; hai màu còn lại có thẻ đặc.
  const lightInk = look === 'light' || (look === 'liquid' && wallpaper.light);
  return { look, wallpaper, auto, lightInk, eyes: oneOf(LUMI_EYES, settings.lumi_eyes) };
}

/** 30 câu chào, cùng danh sách với Android (data/Greetings.kt) và iPhone (GlassCore/Lumi.swift). */
export const GREETINGS = {
  morning: [
    'Chào buổi sáng {name}, hôm nay mình bắt đầu từ việc nào trước?',
    'Sáng nay {name} muốn ưu tiên việc gì trước?',
    'Chào sáng tốt lành {name}, mọi công cụ đã sẵn sàng',
    '{name} ơi, mở đầu buổi sáng thật mượt nào',
    'Một buổi sáng tràn năng lượng cùng {name}',
    'Chào {name}, sáng nay có kế hoạch gì mới không?',
    'Khởi động nhẹ nhàng rồi vào việc thôi {name}',
    'Chào buổi sáng {name}, bắt đầu ngày mới thật gọn nhé',
  ],
  afternoon: [
    'Buổi chiều vui vẻ nhé {name}, Lumi luôn sẵn sàng khi bạn cần.',
    'Chiều nay {name} cần mình phụ một tay việc gì?',
    'Giữ nhịp thật tốt cho buổi chiều nhé {name}',
    'Chào {name}, chiều nay tập trung hoàn thành mục tiêu nào?',
    '{name} ơi, xử lý gọn nốt đầu việc chiều nay nhé',
    'Một buổi chiều thật hiệu quả cùng {name}',
    'Chào {name}, mọi ý tưởng chiều nay bắt đầu từ đây',
    'Sẵn sàng tăng tốc buổi chiều cùng {name}',
  ],
  evening: [
    'Chào buổi tối {name}, cần Lumi phụ việc gì không?',
    'Tối nay {name} muốn tổng kết hay lên lịch cho ngày mai?',
    'Chào {name}, một buổi tối thật thư thái và gọn việc',
    '{name} ơi, để Lumi phụ bạn nốt phần việc tối nay nhé',
    'Chào buổi tối {name}, mình đang lắng nghe bạn đây',
    'Tối nay {name} có ý tưởng nào muốn thử nhanh không?',
    'Khép lại ngày thật êm và hiệu quả nhé {name}',
  ],
  night: [
    'Khuya rồi {name}, cần Lumi phụ nốt việc gì không?',
    'Chào {name}, không gian đêm yên tĩnh rất hợp lên ý tưởng',
    '{name} ơi, việc lặp lại cứ giao Lumi chạy thay cho nhẹ',
    'Đêm muộn rồi {name}, làm nhanh gọn rồi nghỉ ngơi nhé',
    'Một phiên làm việc đêm thật êm cùng {name}',
    'Chào {name}, cần ghi nhanh ý tưởng trước khi nghỉ không?',
    'Luôn sẵn sàng đồng hành cùng {name} dù đã về khuya',
  ],
};

export const slotOf = (hour) => (hour >= 5 && hour < 12 ? 'morning' : hour >= 12 && hour < 18 ? 'afternoon' : hour >= 18 && hour < 22 ? 'evening' : 'night');

export function greetingFor(slot, name, seed) {
  const list = GREETINGS[slot];
  const text = list[Math.abs(seed) % list.length].replaceAll('{name}', String(name || '').trim() || 'bạn');
  return text[0].toUpperCase() + text.slice(1);
}

/** Khung giờ hiện tại, tự cập nhật khi đồng hồ sang khung khác. */
export function useSlot() {
  const [slot, setSlot] = useState(() => slotOf(new Date().getHours()));
  useEffect(() => {
    const id = setInterval(() => setSlot(slotOf(new Date().getHours())), 60000);
    return () => clearInterval(id);
  }, []);
  return slot;
}

/** Gợi ý ở màn hình trống. Bấm vào chỉ điền ô nhập, chưa gửi, để còn sửa trước. */
export const LUMI_SUGGESTIONS = {
  chat: [
    ['Lên kế hoạch hôm nay', 'Giúp mình lên kế hoạch cho hôm nay. Các việc cần làm: '],
    ['Soạn email', 'Soạn giúp mình một email về việc '],
    ['Tóm tắt văn bản', 'Tóm tắt ngắn gọn nội dung sau: '],
  ],
  agent: [
    ['Tìm trên Chrome', 'Mở Chrome và tìm '],
    ['Mở ứng dụng', 'Mở ứng dụng '],
    ['Dọn thư mục Tải xuống', 'Sắp xếp các tệp trong thư mục Tải xuống theo loại tệp, không xóa tệp nào.'],
  ],
  image_gen: [
    ['Hình nền máy tính', 'Hình nền máy tính tối giản, tông màu '],
    ['Logo', 'Logo đơn giản cho '],
    ['Ảnh sản phẩm', 'Ảnh chụp sản phẩm trên nền trắng: '],
  ],
  web_builder: [['Trang giới thiệu', 'Dựng trang giới thiệu cho '], ['Biểu mẫu đăng ký', 'Dựng trang có biểu mẫu đăng ký cho ']],
  code_studio: [['Viết hàm Python', 'Viết hàm Python để '], ['Giải thích đoạn mã', 'Giải thích đoạn mã sau: ']],
};

# GlassAgent Workspace v1.3.7 beta — Autonomous Windows Computer Use & MCP Desktop Agent

**GlassAgent** là ứng dụng Desktop cho **Windows 10/11** (Electron + React + Python) với giao diện **Lumi** (ba màu Sáng, Kính lỏng, Tối), hỗ trợ đa agent trao đổi trực tiếp trong khung chat (**Điều phối**, **Vision**, **MCP**), điều khiển Windows/Chrome tự động và mở rộng qua **MCP (Model Context Protocol)**.

## Đóng gói tự động thành file `.exe` (1-click)

1. Giải nén thư mục `GlassAgent` vào ổ đĩa bất kỳ (ví dụ `D:\GlassAgent`).
2. **Cách nhanh nhất (1 chạm):** Nhấn đúp **`build-exe.bat`**.
   - Nếu máy chưa có **Python 3.11**, **Node.js 20 LTS**, **PyInstaller** hoặc các gói `npm`, script sẽ tự động gọi **`setup-exe-env.ps1`** để tải và cài đặt đầy đủ.
   - Sau đó tự biên dịch `backend\main.py` thành **`glass-backend.exe`** (PyInstaller) và đóng gói toàn bộ ứng dụng thành bộ cài Windows **`.exe`** tại `desktop\dist-electron\`.
3. **Nếu muốn chỉ thiết lập môi trường trước:** Chuột phải **`setup-exe-env.ps1`** → chọn **Run with PowerShell** (hoặc chạy `powershell -ExecutionPolicy Bypass -File .\setup-exe-env.ps1`), sau đó chạy **`build-exe.bat`** hoặc **`start-dev.bat`** để chạy trực tiếp chế độ dev.

## Tự cập nhật từ GitHub (Cài đặt → Cập nhật)

- Mở **Cài đặt → Cập nhật** → **Kiểm tra bản mới** → **Cập nhật ngay**. Xong sẽ báo *Cập nhật xong*; tắt và mở lại app (hoặc bấm **Khởi động lại**) là chạy bản mới nhất của nhánh `main`.
- **Bản cài .exe:** mỗi lần `main` đổi, GitHub Actions tự đóng gói bộ cài và đăng lên bản phát hành [`latest-pc`](https://github.com/iamwuyt/GlassAgent-Workspace/releases/tag/latest-pc) (kèm `version.json` có SHA-256). App tải bộ cài, kiểm tra SHA-256, khi tắt app sẽ cài im lặng rồi tự mở lại.
- **Windows báo "This content is blocked":** máy đang bật quy tắc *Attack surface reduction* chặn tệp .exe còn mới, ít người dùng. Bấm **Unblock** (có tác dụng 24 giờ), hoặc cho riêng GlassAgent qua quy tắc này bằng PowerShell quyền quản trị:
  `Add-MpPreference -AttackSurfaceReductionOnlyExclusions "$env:LOCALAPPDATA\Programs\GlassAgent","$env:TEMP\glassagent-update\GlassAgent-Setup.exe"`
- **Chạy từ mã nguồn** (`start-dev.bat`): app tải mã nguồn mới nhất, chép đè (giữ `.venv`, `node_modules`), cài thêm thư viện nếu `requirements.txt`/`package.json` đổi, build lại giao diện.
- Key API, lịch sử chat, cài đặt ở `%APPDATA%\GlassAgent\` luôn được giữ nguyên.

## Tính năng chính

- **Giao diện Lumi:** trợ lý Lumi có nét mặt theo việc đang làm, 3 màu, 15 hình nền (5 hình là video), âm thanh riêng, thanh lịch sử cuộc trò chuyện thu gọn bên trái.
- **Đa Agent trao đổi trực tiếp:** Quan sát luồng phối hợp thời gian thực giữa **Agent Điều phối**, **Agent Vision (Computer Use)** và **Agent MCP** ngay trong đoạn chat.
- **Chế độ Mini-Bar nổi (`Always-on-Top`):** Tự thu gọn hoặc bật tay trong **Cài đặt, An toàn** để không che Windows/Chrome, hiển thị đồng hồ đếm ngược, nút **Dừng** và duyệt lệnh 3 nút.
- **Đa nhà cung cấp API và chọn model cho từng việc:** Hỗ trợ **Google Gemini, Groq, Anthropic Claude, OpenAI**, nhiều API key xoay vòng tự động, tải danh sách model thật theo key, kiểm tra kết nối kèm độ trễ (ms) và tự tạm dừng khi hết quota để đổi key chạy tiếp.
- **Giữ nút gửi để nói**: lời nói được đổi thành chữ bằng key Groq, OpenAI hoặc Gemini của bạn và hiện trong ô nhập để xem lại.
- **Icon ở khay hệ thống:** mở, ẩn, tạm dừng, dừng và thoát.
- **An toàn tuyệt đối:**
  - **`Ctrl + Alt + K`**: Global Kill Switch dừng khẩn cấp toàn Windows.
  - **Giới hạn thời gian** đếm ngược tự dừng an toàn khi về `00:00`.
  - **Tầng Đỏ:** chuyển tiền, OTP, mật khẩu, số thẻ và trang ngân hàng luôn bị khóa. Agent dừng lại để bạn tự làm rồi bấm Tiếp tục, kể cả ở chế độ Tự động.
  - **Smart Stop:** tự tạm dừng khi pin dưới 20%, mất mạng, gặp Captcha hoặc đủ số bước (chọn trong Cài đặt).
  - **2 chế độ tự chủ:** *Tự động* hoặc *Xin duyệt* (*Cho phép lần này* / *Luôn luôn cho phép* / *Không cho phép*).
  - Dữ liệu cấu hình, API key và lịch sử chat lưu cục bộ tại `%APPDATA%\GlassAgent\`.

## Tương thích Windows 10 / Windows 11

- Giao diện chạy như nhau trên Windows 10 và Windows 11. Bảng ở khay hệ thống có nền kính mờ từ Windows 11 22H2, bản Windows cũ hơn dùng nền đặc.

## Giao diện Cổ điển (đã lưu trữ)

Từ ngày 23/12/2026, nhánh `main` chỉ còn giao diện Lumi. Giao diện Cổ điển, Studio 5 chế độ và các kiểu chất liệu kính được giữ nguyên vẹn ở nhánh [`archive/classic-ui`](https://github.com/iamwuyt/GlassAgent-Workspace/tree/archive/classic-ui) (commit `193bd35`). Nhánh này chỉ để xem lại, không sửa và không gộp ngược về `main`.

Cấu hình hoặc bản sao lưu cũ đang chọn giao diện khác sẽ tự chuyển sang Lumi khi mở app, các cài đặt còn lại giữ nguyên.

## Nhật ký thay đổi v1.3.8

- Tạo ảnh Gemini / Imagen / OpenAI / OpenRouter / Cloudflare: sửa lỗi báo nhầm “hết quota” khi ảnh trả về thành công (dữ liệu ảnh base64 tình cờ chứa chữ "quota") và gắn sai trạng thái key; gửi đúng tỉ lệ khung hình cho Gemini 2.5 Flash Image.
- Suy nghĩ (Gemini 2.5 Pro/Flash): không còn trả về phần suy nghĩ rỗng — giới hạn token “thinking” để luôn còn chỗ cho câu trả lời.
- OpenAI o-series / GPT-5: dùng `max_completion_tokens`, bỏ `temperature` (trước đây lỗi 400 và bị chuyển sang hãng khác).
- Qwen3 / DeepSeek-R1…: ẩn khối `<think>` khỏi câu trả lời và JSON điều phối.
- Streaming: khi một key/model lỗi giữa chừng, khung chat xóa đoạn chữ dở trước khi model dự phòng trả lời (không còn chữ lặp). Bấm **Dừng** giữ lại phần đã trả lời kèm ghi chú.
- Hết quota → đổi key → **Tiếp tục**: trạng thái chạy được khôi phục đúng; thông báo dễ hiểu thay cho JSON thô.
- Kiểm tra kết nối: không đánh dấu nhầm key hết quota thành “không hợp lệ”; chọn model chat phù hợp để test (không test bằng model ảnh); nếu model chọn không chat được thì vẫn xác nhận key và cảnh báo.
- Nén ngữ cảnh (/compact và tự động): dùng AI tóm tắt thật (trước đây luôn rơi về bản cắt thô do lỗi tham số).
- Agent Vision: tự thu gọn Mini-Bar đúng cách (lỗi gõ nhầm tên chế độ khiến Vision chụp chính cửa sổ GlassAgent). Mini-Bar không còn che mất nút **Cho phép/Từ chối**.
- Dựng Web / Viết Code: lấy đúng khối mã chính (kể cả khi mã dài bị cắt), tăng giới hạn độ dài trang web.
- Xuất Word: loại ký tự điều khiển làm hỏng tệp .docx. Đọc tệp nhị phân không còn đổ ký tự rác vào ngữ cảnh.
- Lịch sử chat không còn lưu ảnh base64 (sessions.json nhẹ hơn hàng MB/ảnh, tự dọn cho dữ liệu cũ).
- Không còn nháy cửa sổ đen khi chạy code / lệnh / MCP trong bản .exe. MCP chờ khởi động lâu hơn (npx tải gói lần đầu).
- Giao diện: lớp “Readable Glass” đảm bảo độ tương phản chữ ≥ 4.5:1 trên nền video sáng/tối, kính trong suốt và các theme Studio sáng (Terranova, ConSentinel); sửa chữ trắng trên nền trắng trong Cài đặt, thanh hết quota, Mini-Bar.
- Cấu hình cũ: tự thay model đã bị nhà cung cấp ngừng (vd. `qwen-qwq-32b`) và giữ bản sao nếu tệp cấu hình hỏng.

### GlassAgent Workspace v1.3.7 beta (bản đóng gói từ 1.3.8 đã rà soát)
- "Kiểm tra kết nối" bằng model tạo ảnh không còn làm Suy nghĩ / Tìm kiếm / Code / Vision chạy nhầm sang model tạo ảnh; Vision chỉ nhận model đã test của Gemini/OpenAI/Claude.
- Mini-Bar: kết thúc nhanh trước khi kịp thu nhỏ không làm cửa sổ nhảy về vị trí cũ; giữ nguyên tuỳ chọn "Luôn trên cùng" sau khi phóng to lại.
- Build: gắn icon cho GlassAgent.exe bằng rcedit (không còn lỗi "Cannot create symbolic link" của winCodeSign).
- Giữ nguyên thiết kế menu trên cùng (không nền) và Mini-Bar sáng như bản gốc.


## Preview giao diện nhanh (không cần build exe)

Chạy `preview-web.bat` (hoặc `cd desktop && npm run preview:web`), trình duyệt mở `http://127.0.0.1:5173/preview.html`.

- Giao diện là đúng code React của app, sửa file `.jsx`/`.css` là trang tự cập nhật ngay (hot reload).
- Mặc định dùng **backend giả** chạy trong trình duyệt (`desktop/src/preview/mockBackend.js`): không gọi API, không tốn quota. Có sẵn kịch bản Agent (hỏi duyệt ở bước 2), Trò chuyện (stream chữ), Tạo ảnh, Dựng web/Code, và nút giả lập điện thoại kết nối / gửi Kĩ Năng / clipboard / lệnh giọng nói (chip PREVIEW góc dưới trái).
- Thêm `#quota` hoặc `#lỗi` vào câu lệnh để thử luồng hết quota / báo lỗi.
- Muốn thử với **backend Python thật**: chạy backend (như `start-dev.bat`) rồi mở `http://127.0.0.1:5173/preview.html?backend=real&token=<mã trong %APPDATA%\GlassAgent\.auth_token>`.
- App Electron thật (`index.html` → `src/main.jsx`) không bị ảnh hưởng; preview có entry riêng `preview.html` và cấu hình riêng `vite.preview.config.js`.

## Kiểm tra và phát hành
- Bản mới chỉ lên `latest-pc` khi mọi bài kiểm đạt, gồm cả bài nối Android và iPhone với PC (xem `.github/workflows/ci.yml`). Mười bản gần nhất được giữ riêng ở mục Releases với thẻ `pc-<số>`.
- Quay về bản cũ: tab Actions, chọn `Dong goi ban cai PC (tu cap nhat)`, bấm Run workflow, ghi thẻ của bản cũ vào ô `ref`. Mã cũ được đóng gói lại với số bản mới, nên app tự thấy như một bản cập nhật.

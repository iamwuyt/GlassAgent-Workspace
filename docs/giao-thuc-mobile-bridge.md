# Giao thức Mobile Bridge PC ⇄ Android (v1)

Tài liệu này mô tả kênh WebSocket LAN giữa GlassAgent Desktop (PC) và GlassAgent Android, rút ra từ code Android hiện tại (`bridge/PcLanWebSocketClient.kt`, `bridge/ClipboardSyncManager.kt`, `bridge/RemoteMicCamStreamer.kt`, `data/SkillRepository.kt`) và đối chiếu với spec gốc. Phía PC (GlassAgent-Workspace) **chưa có** server cho giao thức này; tài liệu là hợp đồng để PC làm theo.

## 1. Kết nối

| Mục | Giá trị |
| --- | --- |
| URL | `ws://<host>:<port>/mobile-bridge` (mặc định cổng `3777`) |
| Vai trò | PC là **server**, Android là **client** |
| Mạng | Cùng Wi-Fi LAN, không TLS (`ws://`) |
| Keep-alive | OkHttp gửi WebSocket ping-frame mỗi 20 giây; ngoài ra có gói `ping` ứng dụng mỗi 4 giây |
| Đóng | Android đóng với mã `1000`, lý do `"bye"`. Không tự kết nối lại; người dùng bấm "Kết nối lại" (dùng QR đã lưu) |

### 1.1. Mã QR ghép đôi (PC hiển thị, Android quét)

```json
{"host":"192.168.1.42","port":3777,"token":"<session-token>","pcName":"DESKTOP-QUYT"}
```

| Trường | Kiểu | Bắt buộc | Ghi chú |
| --- | --- | --- | --- |
| `host` | string | có | IP LAN của PC. Rỗng → QR bị từ chối |
| `port` | int | không | Mặc định `3777`; ngoài 1–65535 → bị từ chối |
| `token` | string | không (nên có) | Android gửi lại nguyên văn trong `auth_hello` |
| `pcName` | string | không | Tên hiển thị; mặc định bằng `host` |

Android lưu nguyên chuỗi QR (`lastPairing`) để kết nối lại. Người dùng cũng có thể dán JSON này bằng tay.

## 2. Khung gói tin

Mọi gói là **một text frame JSON**:

```json
{"type": "<loại gói>", "payload": { ... }}
```

- `type` thiếu → coi như rỗng, bị bỏ qua. `payload` thiếu → coi là `{}`.
- Loại gói không biết → Android bỏ qua im lặng (bên PC cũng nên làm vậy để dễ nâng cấp).
- JSON hỏng → Android ghi log "Gói tin lỗi", không ngắt kết nối.
- Không có `id`, không có xác nhận (ack), không có mã lỗi trả về.
- Thời gian (`ts`, `timestamp`) là epoch **mili giây**.

## 3. Danh sách gói tin

| `type` | Hướng | Android gửi? | Android xử lý khi nhận? |
| --- | --- | --- | --- |
| `auth_hello` | Android → PC | có | — |
| `ping` | 2 chiều | có (mỗi 4 s) | có, trả `pong` |
| `pong` | 2 chiều | có (trả lời `ping` của PC) | có, tính độ trễ |
| `clipboard_sync` | 2 chiều | có | có |
| `remote_voice_cmd` | Android → PC | có | — |
| `remote_camera_frame` | Android → PC | có | — |
| `skill_sync` | 2 chiều (theo spec) | **chưa** | có |
| `agent_dispatch` | PC → Android | — | có |
| `file_push` | PC → Android | — | chỉ ghi log tên tệp |

### 3.1. `auth_hello` (Android → PC)

Gửi ngay khi socket mở, là gói đầu tiên.

```json
{"type":"auth_hello","payload":{"token":"<session-token>","deviceName":"SM-S918B","androidVersion":"14","screenRatio":0.4615}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `token` | string | Token lấy từ QR |
| `deviceName` | string | `Build.MODEL` |
| `androidVersion` | string | `Build.VERSION.RELEASE` |
| `screenRatio` | number | rộng ÷ cao (px) của màn hình lúc kết nối |

PC nên kiểm token; sai thì đóng socket (đề xuất mã `4401`, giống `/ws/agent`). Hiện Android **không chờ phản hồi xác thực**: nó coi là "Đã kết nối" ngay khi socket mở.

### 3.2. `ping` / `pong` (2 chiều)

```json
{"type":"ping","payload":{"ts":1766030000000}}
{"type":"pong","payload":{"ts":1766030000000}}
```

- Bên nhận `ping` trả `pong` với **nguyên `ts`** đã nhận.
- Android gửi `ping` mỗi 4 giây; khi nhận `pong` tính `độ trễ = now − ts` (tối thiểu 1 ms) và hiện "LAN · X ms".
- PC bắt buộc phải trả `pong`, nếu không Android không hiện độ trễ.

### 3.3. `clipboard_sync` (2 chiều)

```json
{"type":"clipboard_sync","payload":{"text":"nội dung","timestamp":1766030000000,"source":"android"}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `text` | string | Văn bản thuần |
| `timestamp` | int | Thời điểm sao chép |
| `source` | `"android"` \| `"pc"` | Nguồn gốc, dùng chống vòng lặp |

- Android gửi khi clipboard máy thay đổi (công tắc "Đồng bộ clipboard" bật, chữ khác lần nhận từ PC và lần gửi trước) hoặc khi bấm nút gửi tay.
- Android chỉ nhận gói có `source == "pc"` (thiếu `source` cũng coi là `pc`). Nội dung nhận được lưu vào ô "Clipboard PC" trong app, **không** tự ghi vào clipboard hệ thống.
- PC nên làm tương tự: bỏ qua gói có `source == "pc"`, và không gửi ngược lại chữ vừa nhận từ Android.

### 3.4. `remote_voice_cmd` (Android → PC)

```json
{"type":"remote_voice_cmd","payload":{"transcript":"mở Chrome và tìm thời tiết","target":"agent"}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `transcript` | string | Kết quả nhận diện giọng nói (vi-VN) |
| `target` | `"agent"` \| `"input"` | Code hiện luôn gửi `"agent"` (đưa lệnh cho Agent PC). Spec có `"input"` = gõ chữ vào ô đang chọn trên PC |

Gửi mỗi lần nhận diện xong một câu, khi bật "Micro cho PC".

### 3.5. `remote_camera_frame` (Android → PC)

```json
{"type":"remote_camera_frame","payload":{"jpegBase64":"/9j/4AAQ..."}}
```

- Ảnh JPEG chất lượng 55, camera sau, đã xoay đúng chiều, độ phân giải mục tiêu 1280×720, Base64 không xuống dòng.
- Tối đa ~5 khung/giây (cách nhau ≥ 200 ms). Mỗi khung khoảng 40–120 KB sau Base64, nên PC cần đặt giới hạn kích thước frame ≥ 1 MB.
- Không có số thứ tự hay timestamp; PC chỉ nên giữ khung mới nhất.

### 3.6. `skill_sync` (2 chiều theo spec; hiện chỉ PC → Android)

Payload là object Kĩ Năng, **có thể** bọc trong `skill`:

```json
{"type":"skill_sync","payload":{"skill":{
  "id":"sk_1766030000000","name":"Điểm danh Shopee","trigger":"điểm danh shopee",
  "mode":"hybrid","humanize":true,
  "steps":[
    {"order":1,"type":"tap","xRatio":0.5,"yRatio":0.82,"targetText":"Điểm danh","resourceId":"com.shopee:id/btn","delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":2,"type":"swipe","fromRatio":[0.5,0.8],"toRatio":[0.5,0.3],"durationMs":400,"delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":3,"type":"input","text":"xin chào","delayRangeSec":[0.8,1.8],"riskTier":"yellow"},
    {"order":4,"type":"wait","durationMs":1500,"delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":5,"type":"back","delayRangeSec":[0.8,1.8],"riskTier":"green"}
  ],
  "memories":[{"tag":"Tự học","text":"Khi hiện popup cập nhật, bấm Để sau."}]
}}}
```

**Object Kĩ Năng**

| Trường | Kiểu | Mặc định khi thiếu |
| --- | --- | --- |
| `id` | string | `sk_<epoch ms>` (thiếu id thì mỗi lần gửi tạo Kĩ Năng mới, nên luôn gửi id) |
| `name` | string | `"Kĩ Năng mới"` |
| `trigger` | string | `""` |
| `mode` | string | `"hybrid"` |
| `humanize` | bool | `true` |
| `steps` | mảng bước | **bắt buộc**: thiếu `steps` thì Android bỏ qua cả gói |
| `memories` | mảng `{tag, text}` | `[]` (`tag` mặc định `"Tự học"`) |

**Bước (`steps[]`)**

| Trường | Dùng cho `type` | Kiểu | Mặc định |
| --- | --- | --- | --- |
| `order` | mọi loại | int | vị trí trong mảng (từ 1) |
| `type` | — | `tap` \| `swipe` \| `input` \| `wait` \| `back` \| `home` | `tap` |
| `xRatio`, `yRatio` | `tap` | số 0.0–1.0 | 0.0 |
| `targetText`, `resourceId` | `tap` (tuỳ chọn) | string | `""` |
| `fromRatio`, `toRatio` | `swipe` | `[x, y]` tỷ lệ 0.0–1.0 | `[0,0]` |
| `durationMs` | `swipe`, `wait` | int | 400 |
| `text` | `input` | string | `""` |
| `delayRangeSec` | mọi loại | `[min, max]` giây | `[0.8, 1.8]` |
| `riskTier` | mọi loại | `green` \| `yellow` \| `red` | `green` |

Toạ độ luôn là tỷ lệ chuẩn hoá theo màn hình, nên PC không cần biết độ phân giải điện thoại. Android lưu Kĩ Năng theo `id` (ghi đè nếu trùng). Đây cũng là định dạng tệp xuất `.json` (bản tệp có thêm vỏ `schemaVersion: "1.0"`, `exportedAt`, `sourceDevice`; khi nhận qua WS, vỏ này không bắt buộc).

### 3.7. `agent_dispatch` (PC → Android)

```json
{"type":"agent_dispatch","payload":{
  "prompt":"Lướt TikTok và thả tim 20 video",
  "skillId":"",
  "loopConfig":{"infinite":false,"durationSec":900},
  "smartStop":{"lowBattery":true,"wifiLost":true,"captchaDetect":true,"targetLimit":20}
}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `prompt` | string | Lệnh ngôn ngữ tự nhiên cho Agent Android |
| `skillId` | string | Nếu trùng id một Kĩ Năng đã có trên máy thì chạy Kĩ Năng đó, bỏ qua `prompt`. Không tìm thấy thì chạy theo `prompt` |
| `loopConfig.infinite` | bool | Chạy không giới hạn thời gian |
| `loopConfig.durationSec` | int | Thời lượng chạy (giây), chỉ áp dụng khi > 0 |
| `smartStop.lowBattery` / `wifiLost` / `captchaDetect` | bool | Bật/tắt điều kiện tự dừng |
| `smartStop.targetLimit` | int | Số mục tiêu tối đa, chỉ áp dụng khi > 0 |

- `loopConfig` và `smartStop` là tuỳ chọn; khi có, chúng **ghi đè vĩnh viễn** cài đặt trên điện thoại (không chỉ cho lần chạy này).
- Android bỏ qua gói nếu người dùng tắt "Điều khiển LAN" hoặc "Nhận lệnh Agent" (mặc định cả hai đang bật).
- Không có gói báo trạng thái/kết quả chạy về PC.

### 3.8. `file_push` (PC → Android)

```json
{"type":"file_push","payload":{"name":"bao-cao.pdf"}}
```

Hiện Android chỉ đọc `name` để ghi log; chưa lưu tệp. Nội dung tệp (ví dụ `mime`, `size`, `dataBase64` hoặc chia khúc) **chưa được định nghĩa**.

## 4. Trình tự điển hình

```
Android                                   PC (server :3777)
   | --- WebSocket upgrade /mobile-bridge --> |
   | --- auth_hello {token,...} ------------> |  kiểm token, sai → close 4401
   | --- ping {ts} (mỗi 4 s) ---------------> |
   | <-- pong {ts} -------------------------- |
   | --- clipboard_sync {source:"android"} -> |
   | <-- clipboard_sync {source:"pc"} ------- |
   | <-- skill_sync {skill} ----------------- |
   | <-- agent_dispatch {prompt,...} -------- |
   | --- remote_voice_cmd / camera_frame ---> |
   | --- close 1000 "bye" ------------------> |
```

## 5. Khoảng trống và rủi ro cần xử lý

1. **PC chưa có server** `/mobile-bridge`, cổng 3777 và màn hình mã QR. Backend PC hiện chỉ nghe `127.0.0.1:8765`, nên server mới phải nghe trên IP LAN (`0.0.0.0`) và được mở trong Windows Firewall.
2. **Android có thể không kết nối được `ws://` trên Android 9+**: app nhắm `targetSdk 35` nhưng Manifest không khai báo `usesCleartextTraffic` hay `networkSecurityConfig`, nên OkHttp sẽ từ chối kết nối không mã hoá ("CLEARTEXT communication not permitted"). Cần thêm network security config cho phép cleartext tới IP LAN, hoặc chuyển sang `wss://`.
3. **Xác thực một chiều**: Android báo "Đã kết nối" trước khi PC chấp nhận token. Đề xuất thêm gói `auth_ok {pcName}` / đóng `4401` khi sai.
4. **Token đi dạng rõ** trong mạng LAN (không TLS).
5. `skill_sync` Android → PC chưa được gửi; nút "Đồng bộ ngay" chưa gửi gói nào.
6. `file_push` chưa có định dạng nội dung.
7. `remote_voice_cmd.target = "input"` có trong spec nhưng code chưa dùng.
8. Không tự kết nối lại khi mất mạng; không có gói báo trạng thái Agent từ Android về PC.
9. Đồng bộ API Key (spec có nhắc) chưa có gói tin nào.

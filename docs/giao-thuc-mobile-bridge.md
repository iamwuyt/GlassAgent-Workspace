# Giao thức Mobile Bridge PC ⇄ Android, iPhone

> **Bản v2 (nhiều máy, mã hóa, trả kết quả lệnh, tự nối lại): đọc [mục 7](#7-giao-thức-v2-nhiều-máy-nối-chéo-iphone-android-pc-cùng-lúc).** Mục 1 đến 6 là nền v1, chỗ nào khác thì theo mục 7.

Tài liệu mô tả mọi gói tin trao đổi giữa **GlassAgent Desktop (PC)** và **GlassAgent Android** qua mạng LAN. Nguồn đối chiếu:

| Phía | Code | Trạng thái |
| --- | --- | --- |
| Android | `bridge/PcLanWebSocketClient.kt`, `bridge/ClipboardSyncManager.kt`, `bridge/RemoteMicCamStreamer.kt`, `data/SkillRepository.kt`, `agent/HybridRunner.kt` | đã có trên nhánh chính |
| Android | gửi Kĩ Năng lên PC (`pushSkill`), nhận `playbook_list`, nút "Chạy trên PC" | PR Android #3, chưa merge |
| PC | `backend/mobile_bridge.py` (server WS, UDP tìm PC, QR) + API `/api/mobile/*` | PR PC #4, **đã merge** |
| Android | thử mọi IP trong QR, tìm PC qua UDP, chờ `auth_ok` (`bridge/PairingCodec.kt`) | PR Android #4, chưa merge |
| PC | gửi `playbook_list` khi ghép nối và khi playbook đổi; API ra lệnh điện thoại chạy Kĩ Năng | PR PC #5, chưa merge (cần cả PR PC #3) |
| PC | `backend/skill_sync.py` (lưu Kĩ Năng điện thoại, danh sách playbook, lệnh chạy chéo) | PR PC #3, chưa merge |

**Nguyên tắc (Quýt chốt):** mỗi máy chỉ chạy việc của mình và ra lệnh chéo cho máy kia. Playbook PC (computer use, Chrome) không bao giờ được chuyển thành Kĩ Năng điện thoại; Kĩ Năng điện thoại (chạm/vuốt qua Trợ năng) không bao giờ chạy trên PC.

Ký hiệu cột "Ai làm": **A** = Android, **P** = PC. Chỗ nào hai bên lệch nhau được đánh dấu ⚠️.

---

## 1. Tổng quan kết nối

| Mục | Giá trị |
| --- | --- |
| Vai trò | PC là **server**, Android là **client** |
| WebSocket | `ws://<IP PC>:<port>/mobile-bridge`, mặc định port `3777`, không TLS |
| UDP tìm PC | port `<port>+1` (mặc định `3778`), broadcast trong LAN |
| HTTP kiểm tra | `GET http://<IP PC>:3777/` → `{"ok":true,"service":"glassagent-mobile-bridge"}` |
| Bind | PC nghe `0.0.0.0` (mọi card mạng). API nội bộ của PC vẫn chỉ ở `127.0.0.1:8765` |
| Kích thước frame tối đa | PC nhận tối đa 16 MB/frame |
| Mã hoá văn bản | UTF-8, JSON |
| Cleartext trên Android | Manifest có `android:usesCleartextTraffic="true"` nên OkHttp cho phép `ws://` |
| Số điện thoại cùng lúc | PC chấp nhận nhiều điện thoại; mỗi máy có `deviceId` riêng |

### 1.1. Vòng đời một kết nối

```
Android                                            PC
  |  (1) quét QR hoặc tìm PC qua UDP                |
  |---- TCP + WebSocket upgrade /mobile-bridge ---->|  accept()
  |---- auth_hello {token, deviceName, ...} ------->|  phải đến trong 10 giây
  |                                                 |  sai/thiếu token:
  |<--- auth_error {message} -----------------------|  → close 4401
  |                                                 |  JSON hỏng / quá 10 s:
  |                                                 |  → close 4400
  |<--- auth_ok {pcName, deviceId, serverTime} -----|  đúng token
  |<--- playbook_list {playbooks} -----------------|  ngay sau auth_ok (PR P#5)
  |                                                 |
  |---- ping {ts}  (mỗi 4 s) ---------------------->|
  |<--- pong {ts} ----------------------------------|
  |<--- ping {ts}  (mỗi 10 s) ----------------------|
  |---- pong {ts} --------------------------------->|
  |                                                 |
  |<==== clipboard_sync / skill_sync / agent_dispatch / file_push
  |====> clipboard_sync / skill_sync / remote_voice_cmd / remote_camera_frame
  |                                                 |
  |---- close 1000 "bye" -------------------------->|  (Android ngắt)
  |<--- close 1001 ---------------------------------|  (PC tắt cầu nối)
  |<--- close 4401 ---------------------------------|  (PC tạo token mới)
```

### 1.2. Mã đóng kết nối

| Mã | Ai gửi | Khi nào | Android nên làm gì |
| --- | --- | --- | --- |
| `1000` | A | Người dùng bấm Ngắt, hoặc kết nối lại | — |
| `1001` | P | PC tắt cầu nối hoặc đổi cổng | Báo "PC đã tắt cầu nối" |
| `4400` | P | Gói đầu tiên không phải JSON, hoặc không có gói nào trong 10 s | Thử lại |
| `4401` | P | Token sai/thiếu, gói đầu không phải `auth_hello`, hoặc PC vừa tạo token mới | Xoá QR đã lưu, yêu cầu quét lại |

Android (PR A#4) hiện "Sai mã ghép nối. Hãy quét lại mã QR trên PC." khi nhận `4401` hoặc `auth_error`; các mã khác hiện "Đã ngắt kết nối". Bản Android trên nhánh chính chưa đọc mã đóng.

### 1.3. Khung gói tin

Mọi gói là **một text frame** chứa:

```json
{"type": "<loại gói>", "payload": { ... }}
```

| Quy tắc | Android | PC |
| --- | --- | --- |
| `type` thiếu | coi là `""`, bỏ qua | coi là `""`, bỏ qua |
| `payload` thiếu hoặc không phải object | coi là `{}` | coi là `{}` |
| JSON hỏng | ghi log "Gói tin lỗi", **không** ngắt | bỏ qua im lặng (trừ gói đầu tiên → `4400`) |
| `type` lạ | bỏ qua im lặng | bỏ qua im lặng |
| Binary frame | không hỗ trợ | không hỗ trợ |
| ID gói, ack, retry | không có | không có |

Thời gian (`ts`, `timestamp`, `serverTime`) luôn là **epoch mili giây** (số nguyên).

---

## 2. Ghép đôi và tìm PC

### 2.1. Mã QR (PC hiển thị trong Cài đặt › Thiết bị)

```json
{"host":"192.168.1.42","port":3777,"token":"Q2x...24 byte urlsafe","pcName":"DESKTOP-QUYT","hosts":["192.168.1.42","10.0.0.5"]}
```

| Trường | Kiểu | Bắt buộc | Ý nghĩa | A đọc? |
| --- | --- | --- | --- | --- |
| `host` | string | có | IP chính của PC (IP ra mạng mặc định, hoặc IP người dùng chọn) | có; rỗng → từ chối QR |
| `port` | int | không | Cổng WS, mặc định 3777; ngoài 1–65535 → từ chối | có |
| `token` | string | có | Mã ghép nối, 32 ký tự urlsafe, lưu trong `mobile_bridge.json` của PC | có |
| `pcName` | string | không | Tên hiển thị; mặc định = `host` | có |
| `hosts` | string[] | không | **Mọi** IPv4 LAN của PC (Wi-Fi, dây, hotspot), IP private đứng trước | PR A#4: thử `host` rồi lần lượt từng IP trong `hosts` |

- QR được nén không khoảng trắng (`separators=(",",":")`).
- Android lưu chuỗi QR (`lastPairing`) để nút "Kết nối lại" dùng. PR A#4: nếu kết nối được nhờ tìm UDP, Android ghi lại QR với IP vừa thành công đứng đầu `hosts` để lần sau thử trước.
- PR A#4: mỗi IP được thử tối đa ~4,5 giây (connect timeout 4 s). Hết IP mà không mở được thì chuyển sang tìm PC qua UDP (2.2).
- Với PR A#4, `host` có thể rỗng nếu `hosts` có ít nhất một IP.
- Người dùng có thể dán chuỗi JSON này bằng tay thay cho quét.
- Token chỉ đổi khi bấm "Tạo mã mới" trên PC; lúc đó mọi điện thoại đang kết nối bị đóng `4401`.

### 2.1b. Nhập tay địa chỉ và mã PIN (khi không quét được QR)

PC chỉ có mã PIN khi người dùng bấm **Tạo mã PIN** trong trang Thiết bị: 6 số, hết hạn sau 10 phút, dùng một lần, sai 5 lần thì bỏ. Điện thoại nhận địa chỉ `IP:cổng`, mở `wss://IP:(cổng+2)/mobile-bridge` rồi gửi gói đầu tiên:

```json
{"type":"pin_hello","payload":{"pin":"482910","deviceName":"SM-S918B"}}
```

PC trả `pin_ok` với `payload` đúng bằng nội dung mã QR ở 2.1 rồi đóng `1000`. Lỗi thì trả `auth_error {message}` rồi đóng `4401`; hiện nguyên `message` cho người dùng.

- Lúc này điện thoại chưa biết `fp`, nên chấp nhận chứng chỉ bất kỳ **chỉ cho kết nối đổi PIN này**, và phải so `fp` nhận được với chứng chỉ vừa thấy: khác nhau thì bỏ kết quả. Mọi kết nối sau đó ghim `fp` như thường.
- Qua cổng thường (`ws://`) PC luôn từ chối.

### 2.2. Tìm PC bằng UDP broadcast

**Android → PC** (PR A#4, UDP tới cổng `port+1` của các địa chỉ: `255.255.255.255`, broadcast của mọi card mạng đang bật trên điện thoại, và `a.b.c.255` đoán từ từng IP trong QR):

```
GLASSAGENT_DISCOVER
```

Byte thô ASCII; PC chỉ kiểm tra **tiền tố** `GLASSAGENT_DISCOVER`, phần sau bỏ qua (có thể dùng để gắn phiên bản).

**PC → Android** (UDP trả về đúng địa chỉ:cổng nguồn):

```json
{"type":"discover_reply","pcName":"DESKTOP-QUYT","port":3777,"hosts":["192.168.1.42","10.0.0.5"],"needsToken":true}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `type` | `"discover_reply"` | cố định |
| `pcName` | string | tên PC |
| `port` | int | cổng WebSocket |
| `hosts` | string[] | các IP để thử |
| `needsToken` | bool | luôn `true`: gói UDP **không** chứa token, điện thoại vẫn phải có token từ QR |

- Không có khung `{type,payload}` ở đây, đây là JSON phẳng.
- Nếu PC không mở được cổng UDP thì chỉ tắt tính năng này; QR vẫn dùng được.
- Android chờ trả lời 1,5 giây, gom mọi `discover_reply`, thêm IP nguồn của gói UDP lên đầu danh sách, rồi thử mở WebSocket tới từng IP **với token cũ trong QR**. Không IP nào được → "Không tìm thấy <pcName>. Kiểm tra PC và điện thoại cùng mạng Wi-Fi, hoặc quét lại mã QR."
- Chỉ chạy khi mọi IP trong QR đều thất bại; chưa có nút "Tìm PC" riêng.

---

## 3. Bảng tổng hợp gói tin WebSocket

| `type` | Hướng | Tần suất | A gửi | A nhận | P gửi | P nhận |
| --- | --- | --- | --- | --- | --- | --- |
| `auth_hello` | A → P | 1 lần khi mở socket | ✅ | — | — | ✅ |
| `auth_ok` | P → A | 1 lần sau xác thực | — | PR A#4 | ✅ | — |
| `auth_error` | P → A | 1 lần, ngay trước `4401` | — | PR A#4 | ✅ | — |
| `ping` | 2 chiều | A: 4 s; P: 10 s | ✅ | ✅ trả `pong` | ✅ | ✅ trả `pong` |
| `pong` | 2 chiều | trả lời `ping` | ✅ | ✅ đo trễ | ✅ | ✅ đo trễ |
| `clipboard_sync` | 2 chiều | khi clipboard đổi | ✅ | ✅ | ✅ | ✅ |
| `remote_voice_cmd` | A → P | mỗi câu nói, hoặc nút "Chạy trên PC" | ✅ | — | — | ✅ |
| `remote_camera_frame` | A → P | ≤ 5 khung/s | ✅ | — | — | ✅ |
| `skill_sync` | 2 chiều | theo thao tác người dùng | PR A#3 | ✅ | ✅ (chỉ gửi trả Kĩ Năng gốc từ điện thoại) | ✅ |
| `playbook_list` | P → A | sau `auth_ok`, và mỗi khi lưu/xoá playbook | — | PR A#3 | PR P#3 + P#5 | — |
| `agent_dispatch` | P → A | theo thao tác người dùng | — | ✅ | ✅ | — |
| `file_push` | P → A | mỗi ảnh/video PC gửi | — | ✅ | ✅ | — |
| `file_cancel` | P → A | PC bấm hủy | — | ✅ | ✅ | — |
| `key_sync_request` | 2 chiều | khi bấm đồng bộ key | ✅ | ✅ | ✅ | ✅ |
| `key_sync` | 2 chiều | trả lời `key_sync_request` | ✅ | ✅ | ✅ | ✅ |

---

## 4. Chi tiết từng gói

### 4.1. `auth_hello` — Android → PC

**Khi nào:** ngay trong `onOpen` của WebSocket, là gói đầu tiên. PC đợi tối đa **10 giây**.

```json
{"type":"auth_hello","payload":{"token":"Q2x...","deviceName":"SM-S918B","androidVersion":"14","screenRatio":0.4615384615}}
```

| Trường | Kiểu | Bắt buộc | Nguồn trên Android | PC xử lý |
| --- | --- | --- | --- | --- |
| `token` | string | có | `token` trong QR | so sánh hằng thời gian (`compare_digest`); rỗng hoặc sai → `auth_error` + `4401` |
| `deviceName` | string | không | `Build.MODEL` | cắt 80 ký tự; mặc định `"Android"` |
| `androidVersion` | string | không | `Build.VERSION.RELEASE` | cắt 20 ký tự |
| `screenRatio` | number | không | rộng ÷ cao (px) lúc kết nối, dọc ≈ 0.45 | chỉ lưu và hiển thị |

**Sau đó:** PC tạo `deviceId` (10 ký tự hex), gửi `auth_ok`, phát sự kiện `mobile_status` lên giao diện PC.

Gửi `auth_hello` lần nữa trong cùng kết nối: PC trả lại `auth_ok` (không có `serverTime`), không kiểm tra lại token.

Android (PR A#4) chỉ báo "Đã kết nối", bắt đầu gửi `ping` và bật đồng bộ clipboard **sau khi nhận `auth_ok`**. Để chạy được với PC bản cũ không gửi `auth_ok`, nếu sau **3 giây** socket vẫn mở mà chưa có `auth_ok` thì Android vẫn coi là đã kết nối. Bản Android trên nhánh chính chưa chờ `auth_ok`.

### 4.2. `auth_ok` — PC → Android

```json
{"type":"auth_ok","payload":{"pcName":"DESKTOP-QUYT","deviceId":"3f9a1c2b7e","serverTime":1766030000123,"mac":"3C:7C:3F:12:34:56"}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `pcName` | string | tên PC hiện tại (có thể khác `pcName` trong QR nếu người dùng đổi tên) |
| `deviceId` | string | id PC gán cho điện thoại này trong phiên; đổi mỗi lần kết nối |
| `serverTime` | int | đồng hồ PC, dùng để ước lượng lệch giờ; vắng mặt nếu là phản hồi `auth_hello` lặp |
| `mac` | string | địa chỉ card mạng đang nối mạng nhà, rỗng nếu không đọc được; điện thoại nhớ lại để gửi gói Wake-on-LAN (tác vụ 389) |

Android (PR A#4) dùng `pcName` này thay tên trong QR. `deviceId` và `serverTime` chưa dùng.

### 4.3. `auth_error` — PC → Android

```json
{"type":"auth_error","payload":{"message":"Sai mã ghép nối. Hãy quét lại mã QR trên PC."}}
```

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `message` | string | câu tiếng Việt có thể hiện thẳng cho người dùng |

Luôn đi kèm đóng `4401` ngay sau đó. Android (PR A#4) hiện `message` cho người dùng, đóng socket và **không** thử IP khác hay tìm UDP nữa.

### 4.4. `ping` / `pong` — hai chiều

```json
{"type":"ping","payload":{"ts":1766030000000}}
{"type":"pong","payload":{"ts":1766030000000}}
```

| Trường | Kiểu | Quy tắc |
| --- | --- | --- |
| `ts` | int | Bên gửi `ping` đặt giờ của mình; bên trả `pong` **chép nguyên** `ts` (thiếu thì dùng giờ hiện tại) |

| | Android | PC |
| --- | --- | --- |
| Chu kỳ gửi `ping` | 4 giây (sau khi socket mở) | 10 giây (sau `auth_ok`) |
| Tính độ trễ khi nhận `pong` | `max(1, now − ts)` → hiện "LAN · X ms" | `max(1, now − ts)` → `latency_ms` của thiết bị |
| Phát hiện mất kết nối | OkHttp ping-frame 20 s, `readTimeout = 0` | gửi `ping` lỗi → dừng vòng ping |

Độ trễ là thời gian **khứ hồi** (RTT), chỉ dùng đồng hồ của bên gửi nên không bị lệch giờ.

### 4.5. `clipboard_sync` — hai chiều

```json
{"type":"clipboard_sync","payload":{"text":"Mã đơn: SPX123","timestamp":1766030000000,"source":"android"}}
```

| Trường | Kiểu | Bắt buộc | Giới hạn | Ý nghĩa |
| --- | --- | --- | --- | --- |
| `text` | string | có | PC bỏ qua nếu rỗng hoặc > 100 000 ký tự | văn bản thuần |
| `timestamp` | int | không | — | thời điểm sao chép (chưa bên nào dùng) |
| `source` | `"android"` \| `"pc"` | nên có | — | chống dội ngược |

**Android gửi** khi: công tắc "Đồng bộ clipboard" bật **và** clipboard hệ thống đổi **và** nội dung khác lần nhận từ PC gần nhất **và** khác lần gửi gần nhất. Hoặc khi người dùng bấm gửi tay.
**Android nhận:** chỉ chấp nhận `source == "pc"` (thiếu `source` cũng coi là `pc`); lưu vào ô "Clipboard PC" trong app, **không** ghi vào clipboard hệ thống.

**PC gửi:** vòng lặp đọc clipboard Windows mỗi **1 giây** khi có điện thoại kết nối và `sync_clipboard` bật. Lần đọc đầu chỉ ghi nhớ (không đẩy nội dung cũ). Bỏ qua chuỗi toàn khoảng trắng, chuỗi trùng lần trước, chuỗi > 100 000 ký tự. Gửi tới **mọi** điện thoại đang kết nối, `source` luôn là `"pc"`.
**PC nhận:** bỏ qua nếu `source == "pc"` (thiếu `source` coi là `android`). Nếu `sync_clipboard` bật thì ghi vào clipboard Windows và nhớ để không đẩy ngược lại. Phát sự kiện `mobile_clipboard` (chữ cắt 2000 ký tự) lên giao diện PC.

### 4.6. `remote_voice_cmd` — Android, iPhone → PC

```json
{"type":"remote_voice_cmd","payload":{"transcript":"mở Chrome tìm giá vàng hôm nay","target":"agent"}}
```

| Trường | Kiểu | Bắt buộc | Ý nghĩa |
| --- | --- | --- | --- |
| `transcript` | string | có | câu nhận diện được (Google SpeechRecognizer, `vi-VN`, lấy kết quả đầu tiên) |
| `target` | `"agent"` \| `"input"` | không (mặc định `agent`) | `agent` = giao lệnh cho Agent PC; `input` = gõ chữ vào ô đang chọn trên PC |

**Android gửi:** khi bật "Micro cho PC"; nghe liên tục, gửi mỗi câu xong, nghỉ 300 ms rồi nghe tiếp (lỗi thì nghỉ 600 ms). Hiện luôn gửi `target: "agent"`.
**iPhone gửi:** cũng có "Micro cho PC", nhưng mỗi câu đi bằng `agent_dispatch` (mục 7) để có tiến độ và nút duyệt; chỉ dùng `remote_voice_cmd` với PC bản cũ.
**PC nhận:** bỏ qua chuỗi rỗng. Nếu `target == "agent"` và `accept_voice_agent` bật: tạo phiên mới "Lệnh giọng nói từ điện thoại" và chạy Agent; Agent đang bận thì từ chối. Kết quả (`{ok, session_id}` hoặc `{ok:false, reason}`) chỉ hiện trên PC qua sự kiện `mobile_voice`, **không** gửi về điện thoại.
**Dùng để chạy playbook PC từ điện thoại (PR A#3):** nút "Chạy trên PC" trong danh sách `playbook_list` gửi:

```json
{"type":"remote_voice_cmd","payload":{"transcript":"[Chạy quy trình đã lưu: Tra giá vàng]","target":"agent"}}
```

Cú pháp `[Chạy quy trình đã lưu: <title>]` trùng với cú pháp nút Chạy của PC, nên Agent PC (`agent_engine.py`) nhận ra và chạy thẳng playbook có `title` đó. `title` phải khớp **chính xác** với `title` trong `playbook_list`.

⚠️ `target: "input"` chưa bên nào làm.

### 4.7. `remote_camera_frame` — Android, iPhone → PC

```json
{"type":"remote_camera_frame","payload":{"jpegBase64":"/9j/4AAQSkZJRgABAQ..."}}
```

| Trường | Kiểu | Giới hạn | Ý nghĩa |
| --- | --- | --- | --- |
| `jpegBase64` | string | PC bỏ nếu rỗng hoặc > 4 MB | ảnh JPEG mã hoá Base64 chuẩn, **không** xuống dòng, **không** có tiền tố `data:` |

**Thông số ảnh từ Android:** camera sau; độ phân giải mục tiêu 1280×720; đã xoay đúng chiều theo `rotationDegrees`; JPEG chất lượng 55; tối thiểu 200 ms giữa hai khung (≤ 5 fps); chỉ gửi khi đã kết nối. Ước lượng 40–120 KB/khung sau Base64, tức khoảng 0,2–0,6 MB/s. iPhone dùng cùng thông số và bỏ khung khi khung trước chưa gửi xong; ẩn app là tắt.
**PC nhận:** chỉ giữ **khung mới nhất** (kèm `ts`, `device_id`); báo giao diện tối đa 1 lần/giây qua `mobile_camera_frame`; giao diện lấy ảnh qua `GET /api/mobile/camera/latest`.
Gói không có số thứ tự hay timestamp.

### 4.8. `skill_sync` — hai chiều (chỉ chở Kĩ Năng điện thoại)

`skill_sync` chỉ dùng cho **Kĩ Năng của điện thoại**: điện thoại gửi lên PC để lưu/xem, PC gửi trả bản sao để khôi phục. Playbook PC **không** đi qua gói này (xem `playbook_list`).

**Khung chung:**

```json
{"type":"skill_sync","payload":{"source":"android","skill":{ ...object Kĩ Năng... }}}
```

| Trường payload | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `source` | `"android"` \| `"pc"` | chống dội ngược. A chỉ nhận `pc` (thiếu = `pc`); P bỏ qua `pc`. PC tự thêm `source:"pc"` khi gửi |
| `skill` | object | Kĩ Năng. Nếu không có `skill`, cả `payload` được coi là Kĩ Năng |

**Object Kĩ Năng (schema 1.0):**

| Trường | Kiểu | Mặc định khi thiếu | Ghi chú |
| --- | --- | --- | --- |
| `id` | string | `sk_<epoch ms>` | khoá để ghi đè; luôn gửi để tránh tạo bản trùng |
| `name` | string | `"Kĩ Năng mới"` | PC cắt 80 ký tự khi làm tiêu đề playbook |
| `trigger` | string | `""` | từ khoá kích hoạt |
| `mode` | string | `"hybrid"` | cách chạy trên điện thoại |
| `humanize` | bool | `true` | thêm độ trễ ngẫu nhiên |
| `steps` | Bước[] | **bắt buộc** | thiếu → A bỏ qua gói; P báo lỗi "không có Kĩ Năng hợp lệ" |
| `memories` | `{tag, text}`[] | `[]` | `tag` mặc định `"Tự học"` |

Các trường chỉ có trên Android (`enabled`, `successRate`, `runs`) **không** gửi đi; khi nhận Kĩ Năng trùng id, Android giữ nguyên ba giá trị cũ (PR A#3).

**Bước (`steps[]`):**

| `type` | Trường riêng | Ý nghĩa |
| --- | --- | --- |
| `tap` | `xRatio`, `yRatio` (0.0–1.0, làm tròn 3 số), `targetText`?, `resourceId`? | chạm |
| `swipe` | `fromRatio: [x,y]`, `toRatio: [x,y]`, `durationMs` (mặc định 400) | vuốt |
| `input` | `text` | gõ chữ vào ô đang chọn |
| `wait` | `durationMs` | chờ |
| `back` | — | nút Quay lại |
| `home` | — | về màn hình chính |

Trường chung mọi bước: `order` (int, mặc định = vị trí từ 1), `delayRangeSec: [min,max]` giây (mặc định `[0.8,1.8]`), `riskTier`: `green` \| `yellow` \| `red` (mặc định `green`).

**Android → PC** (nút "Gửi PC" trong thư viện Kĩ Năng, PR A#3): PC lưu thành playbook **chỉ để xem**:

| Playbook PC | Lấy từ |
| --- | --- |
| `id` | `and_<id Kĩ Năng>` (bỏ ký tự lạ, tối đa 24); gửi lại cùng id thì ghi đè playbook cũ |
| `title` | `name` |
| `keywords` | `trigger` + các từ trong `name` (tối đa 10) |
| `steps` | mỗi bước mô tả bằng câu, ví dụ `Chạm "Điểm danh" (50%, 82%)`, `Vuốt lên`, `Chờ 1.5 giây` |
| `fallback_notes` | nối các `memories[].text` (tối đa 400 ký tự) |
| `platform` | `"android"` → Agent PC không bao giờ tự chọn hay chạy |
| `android_skill_id`, `android_skill` | id và **nguyên bản** Kĩ Năng, để gửi trả không mất toạ độ |

PC phát sự kiện `mobile_skill` lên giao diện. Không có gói xác nhận về điện thoại.

**PC → Android:** chỉ gửi trả `android_skill` đã lưu (khôi phục Kĩ Năng cho điện thoại, ví dụ sau khi cài lại app). Playbook PC thường bị bỏ qua.

Ví dụ:

```json
{"type":"skill_sync","payload":{"source":"android","skill":{
  "id":"sk_1766030000000","name":"Điểm danh Shopee","trigger":"điểm danh shopee","mode":"hybrid","humanize":true,
  "steps":[
    {"order":1,"type":"tap","xRatio":0.5,"yRatio":0.82,"targetText":"Điểm danh","resourceId":"com.shopee.vn:id/btn","delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":2,"type":"swipe","fromRatio":[0.5,0.8],"toRatio":[0.5,0.3],"durationMs":400,"delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":3,"type":"input","text":"xin chào","delayRangeSec":[0.8,1.8],"riskTier":"yellow"},
    {"order":4,"type":"wait","durationMs":1500,"delayRangeSec":[0.8,1.8],"riskTier":"green"},
    {"order":5,"type":"back","delayRangeSec":[0.8,1.8],"riskTier":"green"}
  ],
  "memories":[{"tag":"Tự học","text":"Khi hiện popup cập nhật, bấm Để sau."}]
}}}
```

Tệp `.json` xuất/nhập tay có thêm vỏ ngoài `{"schemaVersion":"1.0","exportedAt":"2026-12-18T03:00:00Z","sourceDevice":"GlassAgent-Android|GlassAgent-Desktop","skill":{...}}`. Qua WebSocket, vỏ này không cần. PC chỉ xuất được tệp này cho playbook có `platform:"android"`.

### 4.9. `agent_dispatch` — PC → Android

```json
{"type":"agent_dispatch","payload":{
  "prompt":"Lướt TikTok và thả tim 20 video",
  "skillId":"",
  "loopConfig":{"infinite":false,"durationSec":900},
  "smartStop":{"lowBattery":true,"wifiLost":true,"captchaDetect":true,"targetLimit":20}
}}
```

| Trường | Kiểu | Bắt buộc | Android xử lý |
| --- | --- | --- | --- |
| `prompt` | string | khi không có `skillId` | lệnh tự nhiên cho Agent điện thoại |
| `skillId` | string | không | trùng id Kĩ Năng trên máy → chạy Kĩ Năng, bỏ `prompt`; không thấy → chạy `prompt`; cả hai rỗng → không làm gì |

**Dùng để PC ra lệnh điện thoại chạy Kĩ Năng (PR P#3):** với playbook `platform:"android"`, PC gửi `{"skillId":"<android_skill_id>","prompt":""}`. Kĩ Năng chạy bằng chính dữ liệu trên điện thoại, không gửi kèm bước.

| `loopConfig.infinite` | bool | không | chạy không giới hạn |
| `loopConfig.durationSec` | int | không | chỉ áp dụng khi > 0 |
| `smartStop.lowBattery` | bool | không | dừng khi pin yếu |
| `smartStop.wifiLost` | bool | không | dừng khi mất Wi-Fi |
| `smartStop.captchaDetect` | bool | không | dừng khi thấy captcha |
| `smartStop.targetLimit` | int | không | chỉ áp dụng khi > 0 |

- Android bỏ qua gói nếu tắt "Điều khiển LAN" hoặc "Nhận lệnh Agent" (mặc định cả hai bật).
- `loopConfig` / `smartStop` **ghi đè vĩnh viễn** cài đặt trên điện thoại, không chỉ cho lần chạy này.
- Lệnh mới dừng lệnh đang chạy rồi chạy lệnh mới.
- Không có gói trả kết quả về PC.
- PC hiện có ô nhập trên giao diện, gửi chỉ `{"prompt": "..."}`; các trường khác gửi được qua `POST /api/mobile/send`.

### 4.10. Chuyển ảnh, video hai chiều (`file_push`, `file_cancel` + HTTP `/files/*`)

WebSocket chỉ báo tin; dữ liệu đi bằng HTTP trên **cùng cổng cầu nối** (mặc định 3777), không giới hạn dung lượng, giữ nguyên byte gốc. Chỉ nhận ảnh và video (danh sách đuôi tệp: `MEDIA_TYPES` trong `backend/file_transfer.py`).

Mọi yêu cầu HTTP có header `X-Glass-Token` (token trong QR, bắt buộc) và `X-Glass-Device` (`deviceId` trong `auth_ok`, để PC biết tên máy). Lỗi trả JSON `{"ok":false,"error":"<câu tiếng Việt hiện thẳng được>"}`.

**PC → Android**

```json
{"type":"file_push","payload":{"id":"7fb0...","name":"Ảnh.png","size":3500000,"mime":"image/png","url":"/files/download/7fb0..."}}
{"type":"file_cancel","payload":{"id":"7fb0..."}}
```

1. PC gửi `file_push` cho từng tệp. Android trả `POST /files/status/{id}` `{"state":"waiting"}` ngay; sau 20 giây không có trả lời thì PC báo "Hãy cập nhật app" (app cũ chỉ ghi log).
2. Android tải lần lượt `GET /files/download/{id}`. Rớt mạng thì tải tiếp bằng `Range: bytes=N-` (trả `206`), tối đa 5 lần liên tiếp không nhận thêm byte nào.
3. Lưu vào `Pictures/GlassAgent` hoặc `Movies/GlassAgent` (MediaStore) rồi báo `{"state":"done"}`; lỗi thì `{"state":"error","message":"..."}`.
4. Android tắt "Chuyển video và tệp qua Wi-Fi" → báo `error` ngay, không tải.

**Android → PC:** `POST /files/upload?id=<uuid>&name=<tên>&size=<byte, 0 = không biết>`, thân gói là byte của tệp, kèm `Expect: 100-continue` để PC từ chối trước khi điện thoại đẩy dữ liệu. PC ghi vào tệp `.part`, đủ byte mới đổi tên; trùng tên thì thêm ` (1)`. Trả `{"ok":true,"name":"<tên đã lưu>"}`. Đứt giữa chừng thì phải gửi lại từ đầu.

| Mã HTTP | Ý nghĩa |
| --- | --- |
| `401` | sai mã ghép nối |
| `403` | PC đang tắt nhận ảnh, video |
| `404` | không có tệp này; không kèm `error` nghĩa là PC bản cũ |
| `409` | tệp trùng id đang gửi, hoặc PC đã hủy nhận |
| `410` | PC đã hủy gửi, hoặc tệp nguồn đã đổi/xóa |
| `415` | không phải ảnh/video (riêng PC nhận thêm `.pdf` của bản quét giấy tờ) |
| `507` | ổ đĩa PC không đủ chỗ |

Mỗi lần chọn tối đa **500 tệp** ở cả hai chiều (`MAX_BATCH` trên PC, `PcFiles.MAX_SEND` trên Android).

Hủy: bên PC gửi `file_cancel`; bên Android gọi `POST /files/status/{id}` `{"state":"canceled"}`.

### 4.11. `playbook_list` — PC → Android (PR P#3, PR A#3)

Gửi danh sách playbook PC để điện thoại **xem và ra lệnh PC chạy**. Điện thoại không bao giờ tự chạy chúng.

```json
{"type":"playbook_list","payload":{"source":"pc","playbooks":[
  {"id":"pb_ab12","title":"Tra giá vàng","steps":["Mở Chrome","Vào trang sjc.com.vn","Đọc bảng giá"],"mode":"browser_cdp"}
]}}
```

| Trường | Kiểu | Giới hạn | Ý nghĩa |
| --- | --- | --- | --- |
| `source` | `"pc"` | — | cố định |
| `playbooks` | mảng | — | **toàn bộ** danh sách; điện thoại xoá danh sách cũ rồi thay bằng danh sách này |
| `playbooks[].id` | string | — | id playbook PC |
| `playbooks[].title` | string | ≤ 80 ký tự; rỗng → điện thoại bỏ qua mục | dùng làm khoá khi ra lệnh chạy |
| `playbooks[].steps` | string[] | tối đa 8 bước | câu mô tả, chỉ để hiển thị |
| `playbooks[].mode` | string | — | `preferred_mode` của PC, ví dụ `browser_cdp`, `desktop_vision` |

- PC bỏ khỏi danh sách các playbook `platform:"android"` (Kĩ Năng điện thoại) và playbook không có tiêu đề.
- Android giữ danh sách trong bộ nhớ (không lưu xuống máy), hiện thẻ "Quy trình trên PC" với nút "Chạy trên PC" → gửi `remote_voice_cmd` (xem 4.6).
- **PC gửi khi nào (PR P#5):** (1) ngay sau `auth_ok`, trước mọi gói khác trừ `auth_ok`; (2) tới mọi điện thoại đang kết nối mỗi khi lưu hoặc xoá playbook trên PC; (3) khi gọi `POST /api/mobile/push-playbooks`.
- PC tự thêm `source:"pc"` nếu thiếu.
- Cần cả PR P#3 (có `skill_sync.py`) và PR P#5; thiếu P#3 thì PC không gửi gói này, không báo lỗi.

### 4.12. `key_sync_request` / `key_sync` — hai chiều (đồng bộ API key)

Quy tắc (Quýt, 19/12): **bên nào bấm đồng bộ thì lấy key của bên kia**, chỉ thêm key chưa có; key trùng bỏ qua; key đã có giữ nguyên (không sửa, không xoá, không đổi key đang dùng).

```json
{"type":"key_sync_request","payload":{"from":"pc"}}
{"type":"key_sync","payload":{"source":"android","keys":[{"provider":"gemini","key":"AIza...","label":""}]}}
{"type":"key_sync","payload":{"source":"android","refused":true,"message":"Điện thoại đang tắt đồng bộ API Key"}}
```

- Bên nhận `key_sync_request` trả ngay `key_sync` với **mọi** key của nó (tối đa 200). Android trả `refused` khi tắt mục "API Key và Model" trong Tùy chọn đồng bộ LAN.
- Bên hỏi chỉ nhận `key_sync` khi đang chờ trả lời (PC chờ 15 s, Android 15 s); gói `key_sync` tự gửi đến bị bỏ qua, nên không ai đẩy key sang máy kia được.
- (Đợt 5) `key_sync` có thể kèm `"bugReport":{"token":"github_pat_...","repo":"chủ/kho"}` là kho góp ý riêng tư. Bên nhận chỉ lưu khi máy mình chưa nối kho nào; không bao giờ thay kho đang có. Gói `refused` không kèm trường này.
- So trùng theo (`provider`, key đã làm sạch: bỏ khoảng trắng, "Bearer ", ký tự vô hình). Key trùng giữa các nhà cung cấp khác nhau vẫn tính là khác.
- `provider` dùng chung id: `gemini`, `groq`, `anthropic`, `deepseek`, `openai`, `mistral`, `openrouter`, `cloudflare`. Android chỉ dùng `gemini`, `deepseek`, `anthropic`, `groq`; key nhà cung cấp khác bị bỏ qua và báo lại.
- PC thêm key mới với nhãn `label` gửi kèm, hoặc "Từ <tên điện thoại>".
- Key đi qua Wi-Fi dạng chữ (ws:// không mã hoá), chỉ sau khi đã ghép nối bằng token. Chỉ đồng bộ trong mạng tin cậy.

---

## 5. Phía PC: cài đặt, API nội bộ và sự kiện giao diện

Không đi qua mạng LAN, chỉ để giao diện PC điều khiển cầu nối.

**Cài đặt** (`<data_dir>/mobile_bridge.json`): `enabled` (true), `port` (3777, chỉ 1024–65535, cấm 8764–8765), `host` (IP in vào QR, trống = tự chọn), `pc_name`, `sync_clipboard` (true), `accept_voice_agent` (true), `receive_files` (true), `receive_dir` (trống = `Downloads/GlassAgent`), `token`.

| API (127.0.0.1:8765) | Việc |
| --- | --- |
| `GET /api/mobile/status` | trạng thái, danh sách điện thoại, QR (`qr_json`, `qr_svg`), `discovery_port` |
| `PUT /api/mobile/settings` | đổi cài đặt; đổi cổng/bật tắt thì khởi động lại server |
| `POST /api/mobile/token/regenerate` | tạo token mới, đóng mọi điện thoại bằng `4401` |
| `POST /api/mobile/send` `{type,payload,device_id?}` | gửi gói `clipboard_sync` / `skill_sync` / `agent_dispatch` / `file_push`; không có điện thoại → 409 |
| `POST /api/mobile/push-playbooks` | (PR P#5) gửi `playbook_list` rồi gửi trả mọi Kĩ Năng điện thoại đã lưu bằng `skill_sync`; trả `{ok, playbooks, skills}` |
| `POST /api/mobile/run-on-phone/{playbook_id}` | (PR P#5) gửi `agent_dispatch {skillId}` cho playbook `platform:"android"`; playbook PC thường → lỗi |
| `POST /api/mobile/sync-keys` `{device_id?}` | (đồng bộ key) gửi `key_sync_request`, chờ điện thoại trả `key_sync`, thêm key chưa có; trả `{ok, added, skipped, unsupported, device, config}` hoặc `{ok:false, error}` |
| `GET /api/mobile/files` | thư mục nhận, công tắc nhận, danh sách tệp đang/đã chuyển |
| `POST /api/mobile/files/send` `{paths,device_id?}` | gửi ảnh/video trên PC xuống điện thoại; trả `{ok, sent, rejected}` |
| `POST /api/mobile/files/{id}/cancel`, `POST /api/mobile/files/clear`, `POST /api/mobile/files/open-dir`, `GET /api/mobile/files/thumb/{id}` | hủy, xóa danh sách đã xong, tạo thư mục nhận, ảnh thu nhỏ |
| `GET /api/mobile/camera/latest` | khung camera mới nhất |

**Sự kiện PC đẩy lên giao diện** qua `/ws/agent`: `mobile_status`, `mobile_log`, `mobile_clipboard`, `mobile_voice`, `mobile_camera_frame`, `mobile_skill`, `mobile_keys` (`direction`: `phone_to_pc` hoặc `pc_to_phone`), `mobile_file` (`transfer`: tiến độ một ảnh/video).

---

## 6. Khoảng trống và rủi ro

| # | Vấn đề | Ảnh hưởng | Đề xuất |
| --- | --- | --- | --- |
| 1 | Android chỉ thử IP và chờ `auth_ok` sau khi PR A#4 được merge | trước đó: token sai vẫn hiện "Đã kết nối" một lúc; PC nhiều card mạng có thể sai IP | merge PR A#4 |
| 2 | Chưa có nút "Tìm PC" riêng; UDP chỉ chạy khi mọi IP trong QR hỏng | — | thêm nút nếu cần |
| 3 | Không tự kết nối lại | rớt Wi-Fi là mất kết nối | thử lại có giãn cách (1, 2, 4… tối đa 30 s) |
| 4 | Token đi dạng rõ trong LAN | ai nghe lén LAN lấy được token | chấp nhận cho LAN gia đình; về sau dùng `wss://` |
| 5 | Gửi video từ điện thoại lên PC bị đứt thì phải gửi lại từ đầu | tốn thời gian với video rất dài | thêm gửi tiếp theo vị trí như chiều PC → điện thoại |
| 6 | `remote_voice_cmd target:"input"` chưa làm | — | — |
| 7 | Không có gói báo trạng thái Agent điện thoại về PC | PC không biết lệnh chạy xong chưa | thêm `agent_status {state, title, roundsDone}` |
| 8 | Đồng bộ API Key (có trong spec) chưa có gói | — | cần thiết kế mã hoá trước khi làm |
| 9 | Chạy playbook PC từ điện thoại dựa vào khớp `title` chính xác | đổi tên playbook mà điện thoại chưa nhận danh sách mới thì lệnh không chạy | PR P#5 đã gửi lại danh sách khi lưu/xoá; về sau có thể thêm gói `run_playbook {id}` |

---

## 7. Giao thức v2: nhiều máy nối chéo (iPhone, Android, PC cùng lúc)

Chốt 22/12/2026. Bổ sung lên v1, không bỏ gói nào: máy v1 vẫn kết nối và dùng được như cũ.

**Mô hình:** PC là trung tâm. Mọi điện thoại (Android, iPhone, không giới hạn số máy) mở **một** kết nối tới PC. Muốn nói với máy khác thì gửi cho PC kèm `to`, PC chuyển tiếp. Vì vậy điện thoại với điện thoại chỉ nối được khi **PC đang mở**. Mỗi máy vẫn tự chạy việc của mình, máy khác chỉ ra lệnh.

### 7.1. Cổng và mã hóa (TLS, ghim chứng chỉ)

| Cổng | Dùng cho |
| --- | --- |
| `port` (3777) | `ws://` và `http://` như v1, cho app cũ |
| `port+1` (3778) | UDP tìm PC, trả lời cả gói broadcast lẫn unicast |
| `tlsPort` = `port+2` (3779) | `wss://<ip>:<tlsPort>/mobile-bridge` và `https://<ip>:<tlsPort>/files/*`, cùng nội dung với cổng 3777 |

PC tự tạo một chứng chỉ (EC P-256, tự ký) và giữ nguyên qua các lần mở app. QR có thêm hai trường:

```json
{"host":"192.168.1.42","port":3777,"token":"...","pcName":"PC","hosts":["192.168.1.42"],"tlsPort":3779,"fp":"<43 ký tự>"}
```

`fp` = base64url **không** có `=` của SHA-256 trên chứng chỉ lá dạng DER.

**Máy khách v2 phải:**
1. Có `fp` thì chỉ mở `wss://`/`https://` ở `tlsPort`, so SHA-256 của chứng chỉ lá với `fp`, bỏ qua tên miền, hạn dùng và CA. **Không bao giờ** lùi về `ws://` khi đã có `fp`.
2. Chứng chỉ khác `fp` ở một IP: coi như IP đó hỏng (có thể là máy khác), thử IP kế tiếp. Không gửi `auth_hello`.
3. QR cũ không có `fp`: mở `ws://` như v1. Nếu `auth_ok` có `tlsPort` và `fp` thì lưu lại, đóng kết nối và nối lại ngay bằng `wss://`.
4. `discover_reply` có thêm `tlsPort`, không có `fp` (gói UDP không đáng tin). Dùng `fp` đã lưu.

**API key chỉ đi qua kết nối TLS.** Trên `ws://`, `key_sync_request` nhận `key_sync {refused:true, message}`. Máy khách cũng không được hỏi hay trả key khi đang ở `ws://`.

iOS: xử lý `urlSession(_:didReceive:completionHandler:)` với `NSURLAuthenticationMethodServerTrust`, lấy chứng chỉ lá, so `fp`, đúng thì trả `.useCredential`; ATS cần mở cho mạng nội bộ. Không cần CryptoKit ngoài SHA-256.

### 7.2. `auth_hello` và `auth_ok` bản v2

```json
{"type":"auth_hello","payload":{"token":"...","proto":2,"deviceKey":"3F2504E0-4F89-11D3-9A0C-0305E82C3301","platform":"ios","deviceName":"iPhone của Quýt","osVersion":"26.1","caps":["agent","files","keys","clipboard"]}}
{"type":"auth_ok","payload":{"pcName":"PC","deviceId":"a1b2c3d4e5","serverTime":1766030000123,"proto":2,"secure":true,"tlsPort":3779,"fp":"..."}}
```

| Trường | Ý nghĩa |
| --- | --- |
| `proto` | `2`. Thiếu = máy v1 |
| `deviceKey` | chuỗi 8 đến 128 ký tự, cố định theo máy. PC suy ra `deviceId` từ nó nên **`deviceId` giữ nguyên qua các lần kết nối lại** |
| `platform` | `android` \| `ios`. Thiếu = `android` |
| `osVersion` | thay cho `androidVersion` (vẫn đọc trường cũ) |
| `caps` | việc máy này **nhận** được từ máy khác, xem bảng dưới |

| `caps` | Nghĩa |
| --- | --- |
| `agent` | nhận `agent_dispatch` có `prompt` |
| `skills` | có Kĩ Năng: trả lời `skill_list_request`, chạy `agent_dispatch.skillId` |
| `files` | nhận ảnh, video |
| `keys` | trả lời `key_sync_request` |
| `local` | (Đợt 5) hiểu cờ `local` của `agent_dispatch`: chạy câu lệnh bằng bộ lệnh tại máy, không gọi AI |
| `clipboard` | nhận clipboard |

Cùng `deviceKey` kết nối lần nữa: kết nối cũ bị đóng mã **`4409`**. Nhận `4409` trên kết nối đang dùng thì **không** tự nối lại.

### 7.3. Danh sách máy: `peer_list` (PC → mọi máy)

Gửi ngay sau `auth_ok` và mỗi khi có máy vào hoặc ra. Luôn là toàn bộ danh sách, không gồm chính máy nhận.

```json
{"type":"peer_list","payload":{"self":"a1b2c3d4e5","peers":[
  {"id":"pc","name":"DESKTOP-QUYT","platform":"pc","caps":["agent","playbooks","files","keys","clipboard"],"proto":2,"secure":true},
  {"id":"0f9e8d7c6b","name":"SM-S918B","platform":"android","osVersion":"16","caps":["agent","skills","files","keys","clipboard"],"proto":2,"secure":true}
]}}
```

Máy v1 có `proto:1` và `caps:[]`: hiện được nhưng chưa chọn làm máy nhận được, cần cập nhật app.

### 7.4. Gửi cho máy khác: `to`, `from`

Hai trường nằm ở **vỏ gói**, cạnh `type`:

```json
{"type":"agent_dispatch","to":"0f9e8d7c6b","payload":{"cmdId":"c-1","prompt":"mở YouTube"}}
{"type":"agent_dispatch","from":"a1b2c3d4e5","fromName":"iPhone của Quýt","payload":{"cmdId":"c-1","prompt":"mở YouTube"}}
```

- `to`: id trong `peer_list`, `"pc"`, hoặc `"all"` (mọi máy khác, gồm PC; chỉ cho `agent_dispatch` và `clipboard_sync`). Thiếu `to` = `"pc"`.
- `from`, `fromName` do **PC điền**, máy gửi điền gì cũng bị bỏ. Gói của chính PC không có `from`.
- Trả lời thì gửi `to` = `from` của gói nhận được; không có `from` thì không cần `to`.
- PC chỉ chuyển: `agent_dispatch`, `cmd_status`, `clipboard_sync`, `key_sync_request`, `key_sync`, `skill_list_request`, `skill_list`.

Không chuyển được thì máy gửi nhận:

```json
{"type":"route_error","payload":{"to":"0f9e8d7c6b","type":"agent_dispatch","cmdId":"c-1","code":"offline","message":"Máy nhận không còn kết nối."}}
```

`code`: `offline`, `outdated` (máy nhận còn v1), `unsupported` (thiếu `caps` hoặc loại gói không được chuyển), `insecure` (key qua kết nối không mã hóa), `disabled` (PC tắt chuyển tiếp). `message` hiện thẳng cho người dùng được.

### 7.5. Ra lệnh và nhận kết quả: `agent_dispatch`, `cmd_status`

Một gói lệnh dùng chung cho mọi máy nhận:

| Máy nhận | `payload` |
| --- | --- |
| PC | `cmdId`, `prompt`, hoặc `playbookId` lấy từ `playbook_list` |
| Android | `cmdId`, `prompt`, hoặc `skillId` lấy từ `skill_list` (và các trường cũ ở 4.9) |
| iPhone | `cmdId`, `prompt` |

`remote_voice_cmd` vẫn dùng được; có `cmdId` thì cũng được trả `cmd_status`.

`cmdId` do máy gửi tự đặt (tối đa 64 ký tự, không trùng). Máy nhận trả:

```json
{"type":"cmd_status","to":"a1b2c3d4e5","payload":{"cmdId":"c-1","state":"done","message":"Giá vàng SJC hôm nay là ..."}}
```

| `state` | Nghĩa | Kết thúc |
| --- | --- | --- |
| `queued` | máy đang bận, đã xếp hàng | |
| `running` | đã bắt đầu | |
| `approval` | đang chờ duyệt trên máy chạy; `message` là việc cần duyệt | |
| `paused` | đang tạm dừng (chỉ PC gửi) | |
| `done` | xong; `message` là câu trả lời cuối | ✅ |
| `error` | lỗi hoặc bị dừng; `message` là lý do | ✅ |
| `rejected` | không nhận lệnh (bận, tắt nhận lệnh, thiếu quyền) | ✅ |

- `message` tối đa 4000 ký tự. Bỏ qua `state` lạ.
- **Máy ra lệnh mất kết nối giữa chừng** (iPhone ra nền): PC giữ trạng thái **mới nhất** của từng lệnh trong 30 phút và gửi lại ngay sau `peer_list` khi máy đó nối lại. Có thể nhận trùng một trạng thái.

**Tiến độ kèm theo (chỉ khi lệnh chạy trên PC, đều có thể vắng mặt):** `step` số bước đã làm, `action` tên bước vừa làm, `remaining` và `limit` số giây còn lại và số giây cho phép, `ask` mã câu hỏi khi `state` là `approval`, `control: true` nếu điều khiển từ xa được, `guard` khi `state` là `paused` vì PC tự dừng: `red` (Tầng Đỏ) hoặc `smart_stop`. PC gửi lại khi xong một bước hoặc đổi trạng thái, không gửi mỗi giây; máy nhận tự đếm lùi.

**Lệnh tại máy (Đợt 5):** `agent_dispatch {cmdId, prompt, local:true}` mang một câu ngắn có trong `rules.json`, ví dụ "đổ chuông máy này", "bật không làm phiền", "chuyển giao diện tối". Chỉ gửi cho máy có `caps` `local`, vì app cũ không hiểu cờ này và sẽ đưa câu cho AI. Bên nhận chỉ chạy bằng bộ lệnh tại máy; không khớp thì trả `cmd_status` `rejected`, không chuyển sang AI. Việc Tầng Cam vẫn hỏi như thường.

### 7.5b. Điều khiển lệnh đang chạy trên PC: `cmd_control`

```json
{"type":"cmd_control","payload":{"cmdId":"c-1","action":"allow","ask":"3f2a9c1d"}}
```

`action`: `pause`, `resume`, `stop`, `allow` (cho phép một lần), `deny`. Quy tắc:

- Chỉ nhận qua kết nối mã hóa, và chỉ cho lệnh do chính máy đó gửi.
- `allow` và `deny` phải kèm đúng `ask` của câu hỏi đang chờ. Câu hỏi đã được trả lời hoặc PC đang hỏi việc khác thì bị từ chối.
- Không có “luôn cho phép” từ xa; việc đó chỉ bật được trên PC.
- Không làm được thì PC gửi `route_error` có `type: "cmd_control"`, `code`: `insecure`, `unsupported`, `gone`. Lệnh vẫn chạy bình thường, đừng coi là lệnh bị từ chối.

### 7.6. Danh sách Kĩ Năng: `skill_list_request`, `skill_list`

```json
{"type":"skill_list_request","to":"0f9e8d7c6b","payload":{}}
{"type":"skill_list","from":"0f9e8d7c6b","fromName":"SM-S918B","payload":{"skills":[{"id":"sk_1","name":"Điểm danh Shopee","trigger":"điểm danh shopee"}]}}
```

Quy trình của PC vẫn đến qua `playbook_list` (4.11) ngay sau khi kết nối.

### 7.7. Ảnh, video sang máy khác

`POST /files/upload?id=&name=&size=&to=<đích>`. `to` là `pc` (mặc định), một id, nhiều id cách nhau dấu phẩy, hoặc `all`. Chỉ tải lên **một lần**, PC phát cho từng máy.

1. PC nhận đủ tệp, trả `{"ok":true,"name":"...","relayed":["0f9e8d7c6b"]}`. Không máy nhận nào hợp lệ → `409` kèm `error`.
2. PC gửi `file_push` (4.10) cho từng máy nhận, có `from`, `fromName` ở vỏ gói. Máy nhận tải và báo `/files/status` như cũ.
3. Khi một máy nhận xong hoặc lỗi, máy gửi được báo:

```json
{"type":"file_status","payload":{"id":"<id đã dùng khi upload>","to":"0f9e8d7c6b","toName":"SM-S918B","state":"done","message":""}}
```

`state`: `done`, `error`, `canceled`. PC xóa bản tạm sau khi mọi máy nhận đã xong; máy nhận lỗi còn 10 phút để tải lại. Tệp không gửi cho PC thì không lưu vào thư mục nhận của PC.

### 7.8. API key và clipboard giữa các máy

- **Key:** quy tắc 4.12 giữ nguyên, thêm `to`: bên bấm lấy key của **máy đã chọn**. Chỉ nhận `key_sync` có `from` đúng máy vừa hỏi. Cả hai máy phải nối TLS, nếu không nhận `route_error` `insecure`.
- **Clipboard:** điện thoại gửi `clipboard_sync` không có `to` thì PC ghi vào clipboard của PC **và** chuyển cho mọi điện thoại khác (`source:"pc"` để app v1 cũng nhận, có `from`, `fromName`). Máy nào tự ghi vào clipboard hệ thống phải nhớ nội dung vừa nhận để không gửi ngược.

### 7.9. Tự nối lại

Khi rớt mà người dùng không bấm Ngắt: thử lại sau 1, 2, 4, 8, 15 rồi 30 giây, và ngay khi có mạng trở lại hoặc app vào tiền cảnh. Mỗi lần: các IP đã biết, rồi tìm qua UDP. Dừng hẳn khi: người dùng bấm Ngắt, mã `4401`, mã `4409`. Kết nối xong thì đặt lại về 1 giây.

### 7.10. Mã đóng bổ sung

| Mã | Khi nào | Tự nối lại? |
| --- | --- | --- |
| `4409` | cùng `deviceKey` vừa kết nối ở chỗ khác | không |
| `1001` | PC tắt cầu nối hoặc đang khởi động lại | có |

### 7.11. Dữ liệu mẫu

| Đầu vào | Kết quả |
| --- | --- |
| `fp` của chuỗi byte ASCII `GlassAgent` (thay cho DER) | `Mxl0t6PBS2HtyDw2T9Ma0KhFbGJseEpVQuB54JrZcuY` |
| `deviceId` từ `deviceKey` `3F2504E0-4F89-11D3-9A0C-0305E82C3301` | `4ce2fd6137` (10 ký tự đầu của SHA-256 hex; máy khách không cần tự tính, đọc từ `auth_ok`) |

### 7.12. Công cụ MCP của PC trên điện thoại: `mcp_list_request`, `mcp_list`, `mcp_call`, `mcp_result`

PC có `"mcp"` trong `caps` của mình ở `peer_list` thì điện thoại xem và gọi được các công cụ MCP đang nối trên PC. Chỉ chạy qua kết nối mã hóa (cổng+2), và khi PC đang bật nhận lệnh từ điện thoại.

- Điện thoại → PC `mcp_list_request` `{}`. PC trả `mcp_list`:
  `{"servers": [{"name": "ghi chú", "state": "on", "tools": [{"name": "search", "description": "Tìm ghi chú", "args": ["query", "limit?"], "tier": "green"}]}], "message": ""}`.
  `state`: `on`, `idle` (sẽ tự nối khi gọi), `connecting`, `error`, `off`. Công cụ Tầng Đỏ không có trong danh sách. `message` khác rỗng là lý do không có gì để xem.
- Điện thoại → PC `mcp_call` `{"id": "...", "server": "ghi chú", "tool": "search", "arguments": {...}, "ask": ""}`.
- PC → điện thoại `mcp_result` `{"id": "...", "state": "...", "text": "...", "ask": "..."}`:
  - `done`: xong, `text` là kết quả.
  - `error`: chưa làm được, `text` nói lý do; thiếu tham số thì kèm lược đồ đầy đủ.
  - `ask`: công cụ Tầng Cam, chưa chạy. Điện thoại hiện nguyên `text` cho người dùng; bấm Cho phép thì gửi lại đúng lượt gọi đó kèm `ask`. Mã dùng một lần, trong 5 phút, đúng máy và đúng nội dung đã hỏi.
  - `red`: bị khóa, không có cách nào cho phép.

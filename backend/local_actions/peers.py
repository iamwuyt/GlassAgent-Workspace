"""Nhóm 47: nhiều máy cùng nối qua mạng nhà."""
from __future__ import annotations

import time
from typing import Any, List

import lan_doctor
import skill_sync

from . import calc, clock, clocks, files
from .capture import send_files
from .lan import _also, _need_phones, tell
from .network import cut_all
from .registry import Context, LocalError, Plan, Reply, action, careful, slow
from .router import Match

BATTERY = "máy còn bao nhiêu pin"
MIRROR = "đưa thông báo lên máy tính"
MIRROR_OFF = "tắt gương thông báo"


def _bridge(ctx: Context) -> Any:
    bridge = ctx.bridge()
    if not bridge or not bridge.running:
        raise LocalError("Phần nối điện thoại đang tắt. Bạn bật lại ở phần Thiết bị trong Cài đặt nhé.")
    return bridge


@action("461")
def pair(_m: Match, ctx: Context) -> Reply:
    _bridge(ctx)
    # Mã QR chứa khóa ghép đôi nên chỉ hiện ở trang Kết nối, không đưa vào cuộc trò chuyện.
    return Reply("Đã mở mã QR ở trang Kết nối. Điện thoại mới mở GlassAgent rồi quét là xong, máy đang nối vẫn giữ nguyên.", show={"what": "pair"})


@action("462")
def push_playbooks(_m: Match, ctx: Context) -> str:
    phones = _need_phones(ctx)
    listing = skill_sync.playbook_list_frame(ctx.store)
    frames = [listing, *skill_sync.outgoing_skill_frames(ctx.store)]
    if len(frames) == 1 and not listing["payload"]["playbooks"]:
        raise LocalError("Máy tính chưa lưu quy trình nào để gửi.")
    for frame in frames:
        ctx.wait(_bridge(ctx).send(frame["type"], frame["payload"]))
    return f"Đã gửi {len(listing['payload']['playbooks'])} quy trình của máy tính sang {len(phones)} điện thoại" + (
        f", kèm {len(frames) - 1} Kĩ Năng điện thoại đã lưu trên máy tính." if len(frames) > 1 else ".")


@action("463")
def send_everywhere(_m: Match, ctx: Context) -> str:
    phones = _need_phones(ctx)
    chosen = [p for p in files.explorer()[1] if p.is_file()]
    if not chosen:
        raise LocalError("Bạn chọn tệp cần gửi trong File Explorer trước nhé.")
    return send_files(ctx, chosen, phones)


@action("464")
def batteries(_m: Match, ctx: Context) -> str:
    phones = _need_phones(ctx)
    said = ctx.wait(_bridge(ctx).ask(BATTERY))
    if not said:
        raise LocalError("Điện thoại không trả lời. Bạn mở app GlassAgent trên điện thoại rồi thử lại nhé.")
    return "\n".join(f"{name}: {words}" for name, words in said.items()) + "".join(
        f"\n{c.device_name}: chưa trả lời" for c in phones if c.device_name not in said)


@careful("465")
def mirror(m: Match, ctx: Context) -> Plan:
    bridge = _bridge(ctx)

    def turn(on: bool, phrase: str) -> int:
        bridge.quiet_until = 0
        ctx.wait(bridge.update_settings({"phone_notices": on}))
        return tell(ctx, phrase)
    if m.op == "off":
        return Plan("", lambda: "Đã tắt hiện thông báo điện thoại." + _also(turn(False, MIRROR_OFF)))

    def do() -> str:
        count = turn(True, MIRROR)
        ctx.on_undo("Đưa thông báo điện thoại lên máy tính", lambda: turn(False, MIRROR_OFF))
        return ("Máy tính đã sẵn sàng hiện thông báo của điện thoại Android. " + (
            "Bạn xem điện thoại, đồng ý ở câu hỏi vừa hiện và cấp quyền Truy cập thông báo cho GlassAgent." if count
            else "Khi điện thoại đã nối, bạn nói \"đưa thông báo lên máy tính\" trên điện thoại để cấp quyền."))
    return Plan("Hiện thông báo của điện thoại Android lên góc màn hình máy tính này. Người ngồi cạnh có thể đọc được tin nhắn của bạn. "
                "Tin có mã xác minh thì điện thoại không gửi. iPhone không cho ứng dụng đọc thông báo nên không dùng được.", do)


@action("466")
def hush(m: Match, ctx: Context) -> str:
    bridge = _bridge(ctx)
    if not bridge.settings.get("phone_notices"):
        raise LocalError("Bạn chưa bật hiện thông báo điện thoại nên không có gì để tạm dừng.")
    before = bridge.quiet_until
    ctx.on_undo("Tạm dừng thông báo điện thoại", lambda: setattr(bridge, "quiet_until", before))
    if m.op == "resume":
        bridge.quiet_until = 0
        return "Thông báo điện thoại hiện lại rồi."
    seconds = int(m.args["sec"])
    bridge.quiet_until = time.time() + seconds
    return f"Tạm không hiện thông báo điện thoại trong {clock.spoken_length(seconds)}."


@action("467")
def focus_together(m: Match, ctx: Context) -> str:
    said = clocks.countdown(Match("41", "", "green", "", {"sec": m.args["sec"], "what": "focus"}), ctx)
    return said + _also(tell(ctx, f"tập trung {clock.spoken_length(int(m.args['sec']))}"))


@slow("469", "Đang đo tốc độ truyền trong mạng nhà…")
def speed(_m: Match, ctx: Context) -> str:
    phones: List[Any] = _need_phones(ctx)
    lines = []
    for phone in phones:  # lần lượt từng máy để không giành băng thông của nhau
        found = ctx.wait(_bridge(ctx).speed(phone), 60)
        lines.append(f"{phone.device_name}: " + (f"{calc.pretty(round(found / 1024 ** 2, 1))} MB/s" if found else "không trả lời"))
    return "Tốc độ truyền thực tế từ máy tính:\n" + "\n".join(lines)


careful("420")(cut_all)


@careful("470")
def open_firewall(_m: Match, ctx: Context) -> Plan:
    bridge = _bridge(ctx)
    state = lan_doctor.check(bridge.port, bridge.pairing()["host"])
    if not state["supported"]:
        raise LocalError("Chỉ Windows mới cần mở tường lửa.")
    if state["firewall"] == "open":
        tail = " Nhưng mạng đang để Công cộng, bạn đổi sang Riêng tư trong Cài đặt mạng thì điện thoại mới vào được." if state["network"] == "public" else ""
        return Plan("", lambda: f"Tường lửa đã cho phép cổng {bridge.port} rồi.{tail}")

    def do() -> str:
        lan_doctor.open_port(bridge.port)
        return f"Đã mở cổng {bridge.port} cho mạng riêng. Bạn kết nối lại từ điện thoại nhé."
    return Plan(f"Thêm quy tắc tường lửa cho cổng {bridge.port} đến {bridge.port + 2}, chỉ trong mạng Riêng tư. Windows sẽ hỏi quyền quản trị.", do)

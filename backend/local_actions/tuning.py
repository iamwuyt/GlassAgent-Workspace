"""Nhóm 45 và 50: xem phim, đọc truyện và tùy chỉnh chính Lumi."""
from __future__ import annotations

import json
from typing import Any, Dict

from config_store import DEFAULT_CONFIG

from . import windows
from .admin import _setting
from .browser import _focus
from .lan import _phones, tell
from .pages import _cdp, page
from .registry import Context, LocalError, Plan, Reply, action, careful
from .router import Match

EYES = {"auto": "tự đổi theo nền", "white": "trắng", "black": "đen"}
STOPS = {"battery": ("smart_stop_battery", "pin yếu"), "wifi": ("smart_stop_network", "mất mạng"), "captcha": ("smart_stop_captcha", "gặp captcha"),
         "quota": ("auto_pause_on_quota", "hết lượt gọi")}
LOOK_KEYS = ("lumi_look", "lumi_wallpaper", "lumi_wallpaper_auto", "lumi_eyes", "lumi_gaze", "lumi_saver", "glass_opacity", "glass_blur", "glass_prismatic_rim")
RUN_MODES = {"hybrid": "kết hợp", "script": "thuần kịch bản", "ai": "thuần AI"}
# Các hệ số cố định của kính lỏng, khớp với desktop/src/styles và bản Android.
OPTICS = {"specular": 0.55, "saturate": 1.8, "chromaticDispersion": 0.018}

_PIP = """(async()=>{
  if(document.pictureInPictureElement){await document.exitPictureInPicture();return 'off'}
  const size=v=>v.clientWidth*v.clientHeight;
  const v=[...document.querySelectorAll('video')].filter(v=>v.readyState>0).sort((a,b)=>size(b)*(b.paused?1:4)-size(a)*(a.paused?1:4))[0];
  if(!v)return 'none';
  v.disablePictureInPicture=false;
  await v.requestPictureInPicture();
  return 'on'
})()"""


@action("443")
def picture_in_picture(_m: Match, ctx: Context) -> str:
    said = _cdp(ctx, page(ctx), "Runtime.evaluate", {"expression": _PIP, "awaitPromise": True, "returnByValue": True, "userGesture": True})
    state = said.get("result", {}).get("value")
    if state == "off":
        return "Đã đưa video về lại trang."
    if state != "on":
        raise LocalError("Trang này không có video nào đang mở." if state == "none" else "Trang này không cho tách video ra cửa sổ nhỏ.")
    return "Video đã ra cửa sổ nhỏ, luôn nằm trên các cửa sổ khác. Nói lại lần nữa để đưa về."


@action("446")
def reader(_m: Match, _ctx: Context) -> str:
    name = _focus()
    windows.press("f11")
    return f"Đã đổi {name} sang toàn màn hình, không còn thanh công cụ. Bấm F11 hoặc nói \"thoát đọc truyện\" để trở lại."


# ---------- nhóm 50 ----------
@action("491")
def intro(_m: Match, _ctx: Context) -> Reply:
    return Reply("Lumi chào lại từ đầu đây.", show={"what": "intro"})


@action("492")
def tour(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã mở lại hướng dẫn 8 bước.", show={"what": "tour"})


@action("493")
def sounds(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đã mở bảng nghe thử tiếng và nhạc của Lumi trong Cài đặt.", show={"what": "sounds"})


@action("494")
def gaze(m: Match, ctx: Context) -> str:
    _setting(ctx, "Mắt Lumi nhìn theo chuột", "lumi_gaze", m.op == "on")
    return "Mắt Lumi sẽ nhìn theo con trỏ chuột." if m.op == "on" else "Mắt Lumi thôi nhìn theo con trỏ chuột."


@action("495")
def eyes(m: Match, ctx: Context) -> str:
    _setting(ctx, "Đổi màu mắt Lumi", "lumi_eyes", m.args["q"])
    return f"Mắt Lumi giờ {EYES[m.args['q']]}."


@action("496")
def portrait(_m: Match, _ctx: Context) -> Reply:
    return Reply("Đang vẽ Lumi cỡ 1000 x 1000, nền trong suốt. Ảnh sẽ nằm trong thư mục Ảnh, GlassAgent.", show={"what": "portrait"})


@action("497")
def optics(_m: Match, ctx: Context) -> str:
    now = ctx.store.config["settings"]
    box = {"blur": now.get("glass_blur", 14), "opacity": now.get("glass_opacity", 100) / 100, "prismaticRim": bool(now.get("glass_prismatic_rim", True)), **OPTICS}
    ctx.clips.write(json.dumps(box, ensure_ascii=False, indent=2), ctx, "Chép thông số kính lỏng")
    return "Đã chép thông số kính lỏng dạng JSON: " + ", ".join(f"{k} {str(v).lower() if isinstance(v, bool) else v}" for k, v in box.items())


@action("498")
def run_mode(m: Match, ctx: Context) -> str:
    name = RUN_MODES[m.args["q"]]
    here = "Trên máy tính, Agent luôn kết hợp quy trình đã lưu với AI nên không có công tắc này."
    if not any(c.platform == "android" for c in _phones(ctx)):
        raise LocalError(f"{here} Ba chế độ nằm ở app Android, bạn nối điện thoại rồi nói lại để đổi từ đây nhé.")
    count = tell(ctx, f"chuyển agent sang {name}")
    return f"{here} Mình đã nhờ {count} điện thoại đổi Kĩ Năng sang {name}."


@action("499")
def smart_stop(m: Match, ctx: Context) -> str:
    now: Dict[str, Any] = ctx.store.config["settings"]
    if m.op == "view":
        return "Agent tự dừng khi:\n" + "\n".join(f"{name}: {'đang bật' if now.get(key, True) else 'đang tắt'}" for key, name in STOPS.values())
    key, name = STOPS[m.args["q"]]
    _setting(ctx, "Điều kiện tự dừng", key, m.op == "on")
    return f"Agent sẽ tự dừng khi {name}." if m.op == "on" else f"Agent không tự dừng khi {name} nữa. Các chốt an toàn khác vẫn giữ nguyên."


@careful("500")
def look_again(_m: Match, ctx: Context) -> Plan:
    now, fresh = ctx.store.config["settings"], {key: DEFAULT_CONFIG["settings"][key] for key in LOOK_KEYS}
    before = {key: now.get(key) for key in LOOK_KEYS}
    if before == fresh:
        return Plan("", lambda: "Giao diện đang đúng mặc định rồi.")

    def do() -> str:
        ctx.store.update_settings(fresh)
        ctx.on_undo("Đưa giao diện về mặc định", lambda: ctx.store.update_settings(before))
        return "Giao diện đã về mặc định: màu Sáng, nền trắng. Nói \"hoàn tác\" nếu bạn muốn lấy lại như cũ."
    return Plan("Đưa màu, hình nền, mắt Lumi và kính lỏng về mặc định: màu Sáng, nền trắng #FFFFFF. Khóa API, cuộc trò chuyện và cài đặt khác giữ nguyên.", do)

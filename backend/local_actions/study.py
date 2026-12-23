"""Nhóm 38: học từ vựng, đọc sách, bảng điểm. Thẻ từ nằm trong Tài liệu/GlassAgent/Từ vựng.csv, mở được bằng Excel."""
from __future__ import annotations

import csv
import io
import random
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import chrome_cdp

from . import files, sums
from .calc import fold
from .common import keep, kept, today_name
from .registry import Context, LocalError, action
from .router import Match

HEADER = ["Từ", "Nghĩa", "Khó", "Lần xem"]
HARD = "x"
MAX_CARDS = 5000
_shown: Optional[str] = None  # từ trên thẻ đang mở


def _path() -> Path:
    return files.home() / "Từ vựng.csv"


def _cards() -> List[Dict[str, Any]]:
    try:
        rows = list(csv.reader(io.StringIO(_path().read_text(encoding="utf-8-sig"))))[1:]
    except (OSError, ValueError, csv.Error):
        return []
    return [{"word": r[0], "means": r[1], "hard": r[2].strip() != "", "seen": int(r[3]) if r[3].isdecimal() else 0} for r in ([*row, "", "", ""] for row in rows) if r[0]]


def _table(cards: List[Dict[str, Any]]) -> str:
    out = io.StringIO()
    pen = csv.writer(out, lineterminator="\n")
    pen.writerow(HEADER)
    pen.writerows([c["word"], c["means"], HARD if c["hard"] else "", c["seen"]] for c in cards)
    return out.getvalue()


def _save(cards: List[Dict[str, Any]]) -> None:
    path = _path()
    draft = path.with_suffix(".tmp")
    draft.write_text(_table(cards), encoding="utf-8-sig")  # có BOM thì Excel mới hiện đúng dấu
    try:
        draft.replace(path)
    except PermissionError as exc:
        draft.unlink(missing_ok=True)
        raise LocalError("Tệp Từ vựng.csv đang mở trong Excel nên mình chưa ghi được. Bạn đóng Excel rồi thử lại nhé.") from exc


def _need() -> List[Dict[str, Any]]:
    cards = _cards()
    if not cards:
        raise LocalError("Bạn chưa có thẻ từ nào. Ví dụ: \"thêm từ mới resilient là kiên cường\".")
    return cards


@action("371")
def cards(m: Match, ctx: Context) -> str:
    global _shown
    found = _need()
    if m.op == "export":
        hard = [c for c in found if c["hard"]]
        if not hard:
            raise LocalError("Chưa có từ nào được đánh dấu khó. Lúc ôn thẻ bạn nói \"từ này khó\" nhé.")
        path = files.free_name(files.home() / f"Từ khó {today_name()}.csv")
        path.write_text(_table(hard), encoding="utf-8-sig")
        ctx.on_undo("Xuất từ khó", lambda: files.discard(path))
        return f"Đã xuất {len(hard)} từ khó vào {path}"
    here = next((c for c in found if c["word"] == _shown), None)
    if m.op == "next":
        pool = [c for c in found if c is not here] or found
        # Từ khó được hỏi lại sớm hơn: coi như đã xem ít hơn ba lần.
        low = min(c["seen"] - 3 * c["hard"] for c in pool)
        card = random.choice([c for c in pool if c["seen"] - 3 * c["hard"] == low])
        card["seen"] += 1
        _save(found)
        _shown = card["word"]
        return f"{card['word']}\nBạn thử nhớ nghĩa, rồi nói \"lật thẻ\" để xem."
    if not here:
        raise LocalError("Chưa có thẻ nào đang mở. Bạn nói \"thẻ tiếp theo\" trước nhé.")
    if m.op == "flip":
        return f"{here['word']}: {here['means']}"
    here["hard"] = True
    _save(found)
    return f"Đã đánh dấu \"{here['word']}\" là từ khó, mình sẽ hỏi lại sớm hơn."


@action("372")
def add_card(m: Match, ctx: Context) -> str:
    word, means = (part.strip(" .\"'") for part in re.split(r"\s+(?:nghĩa là|là|=)\s+", m.args["text"], maxsplit=1, flags=re.I))
    found = _cards()
    if not word or not means:
        raise LocalError("Bạn nói đủ từ và nghĩa, ví dụ: \"thêm từ mới resilient là kiên cường\".")
    if len(found) >= MAX_CARDS:
        raise LocalError(f"Bộ thẻ đã có {MAX_CARDS} từ, bạn xóa bớt trong tệp Từ vựng.csv nhé.")
    old = next((c for c in found if fold(c["word"]) == fold(word)), None)
    before = _table(found)
    if old:
        old["means"] = means[:500]
    else:
        found.append({"word": word[:120], "means": means[:500], "hard": False, "seen": 0})
    _save(found)
    ctx.on_undo("Thêm từ mới", lambda: _path().write_text(before, encoding="utf-8-sig"))
    return f"Đã sửa nghĩa của \"{word}\" thành {means}." if old else f"Đã thêm \"{word}\": {means}. Bộ thẻ có {len(found)} từ."


@action("374")
def book_page(m: Match, ctx: Context) -> str:
    now = kept(ctx, "page")
    if m.op == "view":
        if not now:
            raise LocalError("Bạn chưa lưu trang nào. Ví dụ: \"lưu trang sách 120\".")
        return f"Bạn đang đọc tới trang {now['page']}" + (f" của {now['book']}" if now.get("book") else "") + f", lưu ngày {now['day'][8:]}/{now['day'][5:7]}."
    page, name = int(m.args["first"]), m.args.get("text", "").strip()[:120] or (now or {}).get("book", "")
    return keep(ctx, "Lưu trang sách", "page", {"page": page, "book": name, "day": today_name()}, f"Đã nhớ trang {page}" + (f" của {name}." if name else "."))


@action("376")
def average(_m: Match, ctx: Context) -> str:
    said = sums.gpa(ctx.clips.read())
    if not said:
        raise LocalError("Mình chưa đọc được bảng điểm vừa copy. Mỗi dòng một môn, cuối dòng là số tín chỉ và điểm, ví dụ: \"Toán 3 8,5\".")
    return said


@action("379")
def textbook(m: Match, ctx: Context) -> str:
    if m.op == "save":
        path, page = files.pick_one((".pdf",), "tệp PDF"), int(m.args["first"])
        return keep(ctx, "Nhớ trang PDF", "pdf", {"path": str(path), "page": page}, f"Đã nhớ trang {page} của \"{path.name}\". Nói \"mở lại giáo trình\" để đọc tiếp.")
    now = kept(ctx, "pdf")
    if not now:
        raise LocalError("Bạn chọn tệp PDF trong File Explorer rồi nói một lần: \"nhớ giáo trình này trang 45\".")
    path = Path(now["path"])
    if not path.is_file():
        raise LocalError(f"Không còn thấy tệp {path}")
    exe = chrome_cdp._find_browser_exe()  # phần mềm đọc PDF khác không nhận số trang, trình duyệt thì có
    if not exe:
        raise LocalError("Không tìm thấy Chrome hoặc Edge để mở đúng trang.")
    subprocess.Popen([exe, f"{path.as_uri()}#page={now['page']}"])
    return f"Đã mở \"{path.name}\" ở trang {now['page']}."

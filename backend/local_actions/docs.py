"""Nhóm 11: PDF, bảng tính và tệp chữ. Luôn làm ra tệp mới, tệp gốc giữ nguyên."""
from __future__ import annotations

import csv
import html
import io
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, List, Tuple

from . import files, text, windows
from .clipboard import _swap
from .registry import Context, LocalError, Plan, action, careful, slow, stopped
from .router import Match

PDF = (".pdf",)
MAX_TEXT = 50 * 1024 ** 2
MAX_PAGES = 1000
PRINTABLE = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".rtf", ".jpg", ".jpeg", ".png")


# ---------- PDF ----------
def _open(path: Path) -> Any:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        book = PdfReader(path)
        if book.is_encrypted and not book.decrypt(""):
            raise LocalError(f"\"{path.name}\" có đặt mật khẩu nên mình không mở được.")
        if not len(book.pages):
            raise LocalError(f"\"{path.name}\" không có trang nào.")
        return book
    except LocalError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise LocalError(f"\"{path.name}\" bị hỏng nên mình không đọc được.") from exc


def _write(ctx: Context, label: str, target: Path, fill: Callable[[Any], None]) -> Path:
    from pypdf import PdfWriter
    from pypdf.errors import PyPdfError

    target, book = files.free_name(target), PdfWriter()
    try:
        fill(book)
        with target.open("wb") as out:
            book.write(out)
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError) as exc:
        files.discard(target)
        raise LocalError("Có trang PDF bị hỏng nên mình không làm được.") from exc
    except BaseException:
        files.discard(target)
        raise
    ctx.on_undo(label, lambda: files.discard(target))
    return target


@action("101")
def merge(_m: Match, ctx: Context) -> str:
    found = files.pick(PDF, "tệp PDF")
    if len(found) < 2:
        raise LocalError("Cần ít nhất hai tệp PDF để gộp. Bạn giữ Ctrl và bấm chọn các tệp nhé.")
    books = [_open(path) for path in found]

    def fill(out: Any) -> None:
        for book in books:
            out.append(book)
    target = _write(ctx, "Gộp PDF", found[0].with_name(f"PDF gộp {files.stamp()}.pdf"), fill)
    return f"Đã gộp {len(found)} tệp ({sum(len(b.pages) for b in books)} trang) theo thứ tự tên thành {target}"


@action("102")
def split(m: Match, ctx: Context) -> str:
    path = files.pick_one(PDF, "tệp PDF")
    book = _open(path)
    total = len(book.pages)
    if m.op == "range":
        first = int(m.args["first"])
        last = int(m.args.get("last", first))
        if not first <= last <= total:
            raise LocalError(f"\"{path.name}\" có {total} trang nên không lấy được trang {first}" + (f" đến {last}." if last != first else "."))
        name = f"trang {first}" + (f"-{last}" if last != first else "")
        target = _write(ctx, "Tách trang PDF", path.with_name(f"{path.stem} {name}.pdf"), lambda out: out.append(book, pages=(first - 1, last)))
        return f"Đã tách {name} thành {target}"
    if total == 1:
        return "Tệp này chỉ có một trang."
    if total > MAX_PAGES:
        raise LocalError(f"Tệp có {total} trang, mỗi lần mình tách tối đa {MAX_PAGES} trang.")
    folder = files.free_name(path.with_name(f"{path.stem} từng trang"))
    folder.mkdir()
    before, made = ctx.undos[:], []

    def back() -> None:
        files.discard(*made)
        files._back([], [folder])
    try:
        for number in range(total):
            made.append(_write(ctx, "", folder / f"trang {number + 1:0{len(str(total))}d}.pdf", lambda out: out.append(book, pages=(number, number + 1))))
    except BaseException:
        back()
        raise
    finally:
        ctx.undos[:] = before
    ctx.on_undo("Tách trang PDF", back)
    return f"Đã tách {total} trang thành {total} tệp, để ở {folder}"


@action("103")
def rotate(m: Match, ctx: Context) -> str:
    path = files.pick_one(PDF, "tệp PDF")
    book, degrees = _open(path), int(m.args["deg"])
    only = int(m.args["first"]) if "first" in m.args else None
    if only and only > len(book.pages):
        raise LocalError(f"\"{path.name}\" chỉ có {len(book.pages)} trang.")

    def fill(out: Any) -> None:
        out.append(book)
        for number, page in enumerate(out.pages, 1):
            if only in (None, number):
                page.rotate(degrees)
    target = _write(ctx, "Xoay trang PDF", path.with_name(f"{path.stem} đã xoay.pdf"), fill)
    turn = {90: "90° sang phải", 180: "180°", 270: "90° sang trái"}[degrees]
    return f"Đã xoay {f'trang {only}' if only else 'cả tệp'} {turn}, lưu thành {target}"


@slow("104", "Đang nén tệp PDF…")
def shrink(_m: Match, ctx: Context) -> str:
    path = files.pick_one(PDF, "tệp PDF")
    book = _open(path)

    def fill(out: Any) -> None:
        out.append(book)
        for page in out.pages:
            if stopped():
                raise LocalError("Đã dừng, chưa lưu tệp nào.")
            for picture in _pictures(page):
                try:
                    if picture.image and picture.image.mode in ("RGB", "L") and min(picture.image.size) > 64:
                        picture.replace(picture.image, quality=60)
                except Exception:  # ảnh nén kiểu lạ thì để nguyên
                    continue
            page.compress_content_streams()
        out.compress_identical_objects()  # bỏ thứ trùng lặp và thứ không trang nào dùng
    target = _write(ctx, "Nén PDF", path.with_name(f"{path.stem} nén.pdf"), fill)
    old, new = path.stat().st_size, target.stat().st_size
    if new >= old * 0.97:
        ctx.undos.pop()
        files.discard(target)
        return f"\"{path.name}\" ({files.size(old)}) đã gọn sẵn, nén thêm cũng không nhẹ hơn nên mình không tạo tệp mới."
    return f"Đã nén từ {files.size(old)} còn {files.size(new)}, lưu thành {target}. Ảnh trong tệp giảm nét một chút, tệp gốc giữ nguyên."


def _pictures(page: Any) -> List[Any]:
    try:
        return list(page.images)
    except Exception:  # pypdf không đọc được một kiểu ảnh thì bỏ qua ảnh của trang đó
        return []


@action("110")
def info(_m: Match, _ctx: Context) -> str:
    path = files.pick_one(PDF, "tệp PDF")
    book = _open(path)
    box = book.pages[0].mediabox
    wide, high = (round(float(side) * 25.4 / 72) for side in (box.width, box.height))
    facts = [f"\"{path.name}\": {len(book.pages)} trang, {files.size(path.stat().st_size)}, khổ {wide} x {high} mm."]
    try:
        about = book.metadata
        if about and about.creation_date:
            facts.append(f"Ngày tạo: {about.creation_date:%d/%m/%Y}.")
        if about and about.title and about.title.strip():
            facts.append(f"Tiêu đề: {about.title.strip()[:120]}.")
    except (ValueError, KeyError, TypeError):  # ngày ghi sai định dạng
        pass
    return " ".join(facts)


# ---------- tệp chữ và bảng tính ----------
def _read(path: Path) -> Tuple[str, str]:
    """Nội dung tệp chữ và bảng mã của nó."""
    if path.stat().st_size > MAX_TEXT:
        raise LocalError(f"\"{path.name}\" nặng hơn {files.size(MAX_TEXT)} nên mình không mở.")
    raw = path.read_bytes()
    for code in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1258"):
        try:
            kept = "utf-8" if code == "utf-8-sig" and not raw.startswith(b"\xef\xbb\xbf") else code
            return raw.decode(code), kept
        except UnicodeDecodeError:
            continue
    raise LocalError(f"\"{path.name}\" không phải tệp chữ.")


def _records(content: str) -> List[str]:
    """Tách từng dòng của bảng CSV; ô có xuống dòng nằm trong dấu nháy kép vẫn thuộc một dòng."""
    out, quotes = [""], 0
    for line in content.splitlines(keepends=True):
        out[-1] += line
        quotes += line.count('"')
        if quotes % 2 == 0:
            out.append("")
    return [record for record in out if record]


@action("106")
def drop_repeats(m: Match, ctx: Context) -> str:
    if m.op == "clip":
        return _swap(ctx, "Lọc dòng trùng", text.unique_lines, "Đã bỏ các dòng trùng, sẵn sàng để dán:", "Đoạn vừa copy không có dòng nào trùng.")
    path = files.pick_one((".csv", ".txt", ".tsv", ".md", ".log"), "tệp CSV hoặc văn bản")
    content, code = _read(path)
    rows = _records(content) if path.suffix.lower() in (".csv", ".tsv") else content.splitlines(keepends=True)
    seen, kept = set(), []
    for row in rows:
        key = row.strip()
        if not key or key not in seen:
            seen.add(key)
            kept.append(row)
    if len(kept) == len(rows):
        return f"\"{path.name}\" không có dòng nào trùng."
    target = files.free_name(path.with_name(f"{path.stem} đã lọc{path.suffix}"))
    with target.open("w", encoding=code, newline="") as out:
        out.write("".join(kept))
    ctx.on_undo("Lọc dòng trùng", lambda: files.discard(target))
    return f"Đã bỏ {len(rows) - len(kept)} dòng trùng, còn {len(kept)} dòng, lưu thành {target}"


@action("107")
def sort_lines(m: Match, ctx: Context) -> str:
    down = m.op == "za"
    return _swap(ctx, "Sắp xếp dòng", lambda t: text.sort_lines(t, down), f"Đã xếp theo thứ tự {'Z đến A' if down else 'A đến Z'}, sẵn sàng để dán:",
                 "Các dòng đã đúng thứ tự rồi.")


def _cell(value: str) -> Any:
    """Số viết chuẩn thành ô số. Mã có số 0 đứng đầu và số quá dài giữ nguyên là chữ."""
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})", value):
        return int(value)
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})\.[0-9]{1,6}", value):
        return float(value)
    return value


@action("105")
def spreadsheet(m: Match, ctx: Context) -> str:
    from openpyxl import Workbook, load_workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.utils.exceptions import InvalidFileException

    if m.op == "xlsx":
        path = files.pick_one((".csv", ".tsv"), "tệp CSV")
        content = _read(path)[0]
        try:
            split_by = csv.Sniffer().sniff(content[:20000], ",;\t|").delimiter
        except csv.Error:
            split_by = ","
        book, count = Workbook(write_only=True), 0
        sheet = book.create_sheet("Bảng")
        for row in csv.reader(io.StringIO(content, newline=""), delimiter=split_by):
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, _cell(ILLEGAL_CHARACTERS_RE.sub("", value)[:32767]))
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # ô bắt đầu bằng dấu "=" là chữ, không phải công thức
                cells.append(cell)
            sheet.append(cells)
            count += 1
        target = files.free_name(path.with_suffix(".xlsx"))
        book.save(target)
        ctx.on_undo("Đổi CSV sang Excel", lambda: files.discard(target))
        return f"Đã đổi {count} dòng sang Excel: {target}"
    path = files.pick_one((".xlsx", ".xlsm"), "tệp Excel")
    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except (InvalidFileException, KeyError, ValueError, OSError) as exc:
        raise LocalError(f"\"{path.name}\" bị hỏng hoặc có mật khẩu nên mình không đọc được.") from exc
    made: List[Path] = []
    try:
        sheets = book.worksheets
        for sheet in sheets:
            title = re.sub(r'[<>:"/\\|?*]', " ", sheet.title)
            target = files.free_name(path.with_name(f"{path.stem}{f' {title}' if len(sheets) > 1 else ''}.csv"))
            made.append(target)
            with target.open("w", encoding="utf-8-sig", newline="") as out:  # có BOM thì Excel mới hiện đúng tiếng Việt
                csv.writer(out).writerows(["" if v is None else v for v in row] for row in sheet.iter_rows(values_only=True))
    except BaseException:
        files.discard(*made)
        raise
    finally:
        book.close()
    ctx.on_undo("Đổi Excel sang CSV", lambda: files.discard(*made))
    return f"Đã đổi {len(made)} trang tính sang CSV: " + ", ".join(p.name for p in made) + f", để ở {path.parent}"


PAGE = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{ max-width: 720px; margin: 40px auto; padding: 0 20px; font: 17px/1.65 "Segoe UI", system-ui, sans-serif; color: #1f2937; }}
h1, h2, h3 {{ line-height: 1.3; }}
img {{ max-width: 100%; }}
pre {{ padding: 14px; overflow-x: auto; background: #f3f4f6; border-radius: 8px; }}
code {{ font-family: Consolas, monospace; font-size: .92em; }}
table {{ border-collapse: collapse; }}
th, td {{ padding: 6px 12px; border: 1px solid #d1d5db; }}
blockquote {{ margin-left: 0; padding-left: 16px; border-left: 3px solid #d1d5db; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def page_of(path: Path) -> str:
    """Trang HTML từ một tệp Markdown hoặc chữ thường."""
    import markdown
    # Nêu thẳng từng lớp vì bản đóng gói .exe không tra được tên phần mở rộng.
    from markdown.extensions.fenced_code import FencedCodeExtension
    from markdown.extensions.sane_lists import SaneListExtension
    from markdown.extensions.tables import TableExtension

    reader = markdown.Markdown(extensions=[FencedCodeExtension(), TableExtension(), SaneListExtension()], output_format="html")
    reader.preprocessors.deregister("html_block")  # thẻ HTML viết sẵn trong ghi chú hiện ra như chữ, không chạy
    reader.inlinePatterns.deregister("html")
    content = _read(path)[0]
    title = re.search(r"^#\s+(.+)$", content, re.M)
    return PAGE.format(title=html.escape(title[1].strip() if title else path.stem), body=reader.convert(content))


def print_page(page: str, target: Path) -> None:
    """In một trang HTML ra PDF bằng Chrome hoặc Edge chạy ngầm."""
    import chrome_cdp

    exe = chrome_cdp._find_browser_exe()
    if not exe:
        raise LocalError("Cần có Chrome hoặc Edge trên máy để xuất PDF.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        source = Path(temp) / "trang.html"
        source.write_text(page, encoding="utf-8")
        windows.run([exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={temp}/ho-so", f"--print-to-pdf={target}", source.as_uri()], timeout=60)
    if not target.is_file():
        raise LocalError("Trình duyệt không tạo được tệp PDF.")


@action("108")
def web_page(_m: Match, ctx: Context) -> str:
    path = files.pick_one((".md", ".markdown"), "tệp Markdown")
    page = page_of(path)
    target = files.free_name(path.with_suffix(".html"))
    target.write_text(page, encoding="utf-8")
    ctx.on_undo("Đổi Markdown sang HTML", lambda: files.discard(target))
    return f"Đã tạo trang web {target}"


@careful("109")
def print_out(_m: Match, _ctx: Context) -> Plan:
    found = windows.app_windows()
    if not found:
        raise LocalError("Không thấy cửa sổ nào đang mở để in.")
    top = found[0]
    if top.exe == "explorer.exe":
        chosen = [p for p in files.explorer()[1] if p.is_file() and p.suffix.lower() in PRINTABLE]
        if not chosen:
            raise LocalError("Bạn chọn tệp cần in trong File Explorer, hoặc mở tài liệu ra rồi ra lệnh lại nhé.")
        if len(chosen) > 10:
            raise LocalError("Mỗi lần mình in tối đa 10 tệp.")

        def send() -> str:
            for path in chosen:
                windows.print_file(str(path))
            return f"Đã gửi {len(chosen)} tệp tới máy in mặc định."
        return Plan("In " + ", ".join(f"\"{p.name}\"" for p in chosen) + " bằng máy in mặc định.", send)

    def do() -> str:
        windows.focus(top)
        windows.press("ctrl", "p")
        return "Đã mở hộp thoại In, bạn xem lại số trang rồi bấm In nhé."
    return Plan(f"Mở hộp thoại In của \"{top.title[:80]}\".", do)

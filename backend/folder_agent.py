from __future__ import annotations

import datetime
import html
import os
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as _xml_escape_raw

_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_escape(text: str) -> str:
    """Escape for XML and drop control characters that make Word/Excel refuse to open the file."""
    return _xml_escape_raw(_XML_ILLEGAL.sub("", str(text or "")))

from file_analyzer import IMAGE_EXTS, VIDEO_EXTS, analyze_attachment

DOC_EXTS = {".docx", ".xlsx", ".pptx", ".pdf"}

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "dist-electron",
    "build",
    ".next",
    ".cache",
    "$recycle.bin",
    "system volume information",
}

SUPPORTED_TEXT_EXTS = DOC_EXTS | {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss", ".sql", ".sh",
    ".bat", ".ps1", ".ini", ".cfg", ".conf", ".env", ".log", ".c", ".cpp", ".h", ".java",
    ".go", ".rs", ".php", ".rb", ".swift", ".kt", ".r",
}


def _iter_folder_files(folder_path: str, max_depth: int = 3, max_scan: int = 250) -> List[Path]:
    base = Path(folder_path).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        return []
    found: List[Path] = []
    base_parts = len(base.parts)
    for root, dirs, files in os.walk(base):
        cur = Path(root)
        depth = len(cur.parts) - base_parts
        dirs[:] = [
            d for d in sorted(dirs)
            if d.lower() not in SKIP_DIRS and not d.startswith(".") and depth < max_depth
        ]
        for fname in sorted(files):
            if fname.startswith("~$") or fname.startswith("."):
                continue
            fpath = cur / fname
            found.append(fpath)
            if len(found) >= max_scan:
                return found
    return found


def inspect_folder(folder_path: str) -> Dict[str, Any]:
    base = Path(folder_path).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        return {"ok": False, "error": f"Không tìm thấy thư mục: {folder_path}"}

    files = _iter_folder_files(str(base), max_depth=3, max_scan=250)
    supported: List[str] = []
    media_count = 0
    total_bytes = 0
    for f in files:
        ext = f.suffix.lower()
        try:
            total_bytes += f.stat().st_size
        except OSError:
            pass
        rel = str(f.relative_to(base))
        if ext in SUPPORTED_TEXT_EXTS:
            supported.append(rel)
        elif ext in IMAGE_EXTS or ext in VIDEO_EXTS:
            media_count += 1

    return {
        "ok": True,
        "name": base.name or str(base),
        "path": str(base),
        "file_count": len(files),
        "supported_count": len(supported),
        "media_count": media_count,
        "total_size_kb": round(total_bytes / 1024, 1),
        "sample_files": supported[:12],
    }


def _tokenize_query(text: str) -> List[str]:
    words = re.findall(r"[0-9A-Za-zÀ-ỹ_]{2,}", (text or "").lower())
    stop = {"cua", "của", "cho", "với", "voi", "trong", "các", "cac", "những", "nhung", "tổng", "hợp", "file", "thư", "mục", "tệp", "hãy", "hay", "giúp", "giup", "mình", "minh", "bạn", "ban", "the", "and", "for", "with"}
    return [w for w in words if w not in stop]


def build_folder_context(
    folder_path: str,
    query: str = "",
    max_files: int = 35,
    max_total_chars: int = 24000,
) -> Dict[str, Any]:
    """Scan a local folder, extract documents, rank by query relevance, and build a prompt context block."""
    base = Path(folder_path).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        return {"ok": False, "context": f"(Không tìm thấy thư mục: {folder_path})", "files_read": 0}

    all_files = _iter_folder_files(str(base), max_depth=3, max_scan=200)
    if not all_files:
        return {"ok": True, "context": f"(Thư mục {base.name} hiện đang trống.)", "files_read": 0}

    manifest_lines: List[str] = []
    readable_files: List[Tuple[Path, str, int]] = []
    for f in all_files:
        rel = str(f.relative_to(base))
        ext = f.suffix.lower()
        try:
            sz_kb = round(f.stat().st_size / 1024, 1)
        except OSError:
            sz_kb = 0.0
        manifest_lines.append(f"- {rel} ({sz_kb} KB)")
        if ext in SUPPORTED_TEXT_EXTS and sz_kb <= 15360:
            readable_files.append((f, rel, int(sz_kb)))

    q_tokens = _tokenize_query(query)
    extracted: List[Tuple[int, str, str]] = []
    for f, rel, _ in readable_files[:max_files]:
        info = analyze_attachment(str(f), f.name)
        text = (info.get("text") or "").strip()[:4200]
        if not text:
            continue
        score = 0
        rel_l = rel.lower()
        txt_l = text.lower()
        for tok in q_tokens:
            if tok in rel_l:
                score += 6
            if tok in txt_l:
                score += min(5, txt_l.count(tok))
        extracted.append((score, rel, text))

    # Sort highest relevance first while preserving directory order on ties
    extracted.sort(key=lambda item: item[0], reverse=True)

    parts: List[str] = [
        f"=== THƯ MỤC LÀM VIỆC: {base} ({len(all_files)} tệp, đã đọc {len(extracted)} tệp tài liệu) ===",
        "DANH SÁCH TỆP TRONG THƯ MỤC:",
        "\n".join(manifest_lines[:80]),
        "",
        "NỘI DUNG CÁC TỆP ĐÃ TRÍCH XUẤT:",
    ]

    used_chars = sum(len(p) for p in parts)
    files_included = 0
    for _, rel, text in extracted:
        remaining = max_total_chars - used_chars
        if remaining < 300:
            break
        snippet = text[: min(len(text), remaining - 80)]
        block = f"\n--- [TỆP: {rel}] ---\n{snippet}\n"
        parts.append(block)
        used_chars += len(block)
        files_included += 1

    parts.append("=== HẾT DỮ LIỆU THƯ MỤC ===")
    return {
        "ok": True,
        "folder_name": base.name,
        "folder_path": str(base),
        "total_files": len(all_files),
        "files_read": files_included,
        "context": "\n".join(parts),
    }


def _safe_filename(name: str, ext: str) -> str:
    stem = Path(name or "Ket_qua_GlassAgent").stem
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" ._")
    if not cleaned:
        cleaned = f"Ket_qua_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    ext = ext if ext.startswith(".") else f".{ext}"
    return f"{cleaned[:72]}{ext}"


def _write_docx(target: Path, title: str, content: str) -> None:
    """Write a clean, valid Microsoft Word .docx file using only Python stdlib."""
    paras_xml: List[str] = []

    def _add_para(text: str, bold: bool = False, size_half_pt: int = 22, space_after: int = 120) -> None:
        clean = xml_escape(text)
        b_xml = "<w:b/>" if bold else ""
        paras_xml.append(
            f'<w:p><w:pPr><w:spacing w:after="{space_after}"/></w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>{b_xml}'
            f'<w:sz w:val="{size_half_pt}"/></w:rPr>'
            f'<w:t xml:space="preserve">{clean}</w:t></w:r></w:p>'
        )

    _add_para(title, bold=True, size_half_pt=32, space_after=180)
    for raw_line in content.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            continue
        if line.startswith("### "):
            _add_para(line[4:].strip(), bold=True, size_half_pt=24, space_after=100)
        elif line.startswith("## "):
            _add_para(line[3:].strip(), bold=True, size_half_pt=28, space_after=120)
        elif line.startswith("# "):
            _add_para(line[2:].strip(), bold=True, size_half_pt=30, space_after=140)
        else:
            plain = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
            plain = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", plain)
            if plain.lstrip().startswith(("- ", "* ")):
                plain = "• " + plain.lstrip()[2:]
            _add_para(plain, bold=False, size_half_pt=22, space_after=100)

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(paras_xml)}<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)


def _extract_table_rows(content: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for line in content.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and "|" in s[1:-1]:
            cells = [re.sub(r"\*\*(.+?)\*\*", r"\1", c.strip()) for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells):
                continue
            rows.append(cells)
    if rows:
        return rows
    # Fallback: turn lines into 1-column structured sheet
    out = [["Nội dung tổng hợp"]]
    for line in content.splitlines():
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", line.strip())
        if s:
            out.append([s])
    return out


def _col_letter(idx: int) -> str:
    res = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _parse_vn_number(raw: str) -> Optional[str]:
    """Parse Vietnamese and international numbers accurately for Excel numeric cells."""
    s = (raw or "").strip()
    if not s:
        return None
    # Strip trailing % or currency only if purely numeric? Keep currency/units as text to preserve meaning.
    # 1. Vietnamese thousands with dots + decimal comma: 1.500,25 or 85.000.000,5
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+,\d+", s):
        return s.replace(".", "").replace(",", ".")
    # 2. Vietnamese thousands with dots (integer): 1.500 or 85.000.000 (exclude leading 0.xxx like 0.500)
    if re.fullmatch(r"-?[1-9]\d{0,2}(?:\.\d{3})+", s):
        return s.replace(".", "")
    # 3. US/International thousands with commas + optional decimal dot: 1,500 or 1,250,000.50
    if re.fullmatch(r"-?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", s):
        return s.replace(",", "")
    # 4. Vietnamese decimal comma (e.g. 12,5 or 3,75 or -0,25)
    if re.fullmatch(r"-?\d+,\d+", s):
        return s.replace(",", ".")
    # Preserve leading-zero codes and phone numbers as text (e.g. 0912345678, 007)
    if re.fullmatch(r"-?0\d+", s):
        return None
    # 5. Plain standard integer or decimal (e.g. 42, 0.500, 3.14)
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        return s
    return None


def _write_xlsx(target: Path, content: str) -> None:
    """Write a clean, valid Microsoft Excel .xlsx workbook using only Python stdlib."""
    rows = _extract_table_rows(content)
    row_xml_parts: List[str] = []
    for r_idx, row in enumerate(rows, start=1):
        cells_xml: List[str] = []
        for c_idx, val in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            s_val = str(val or "").strip()
            parsed_num = _parse_vn_number(s_val) if r_idx > 1 else None
            if parsed_num is not None:
                cells_xml.append(f'<c r="{ref}"><v>{parsed_num}</v></c>')
            else:
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{xml_escape(s_val)}</t></is></c>')
        row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData></worksheet>'
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="TongHop" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    ct = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _write_html(target: Path, title: str, content: str) -> None:
    lines_html: List[str] = []
    for line in content.splitlines():
        s = line.strip()
        if not s:
            continue
        esc = html.escape(s)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        if esc.startswith("### "):
            lines_html.append(f"<h3>{esc[4:]}</h3>")
        elif esc.startswith("## "):
            lines_html.append(f"<h2>{esc[3:]}</h2>")
        elif esc.startswith("# "):
            lines_html.append(f"<h1>{esc[2:]}</h1>")
        elif esc.startswith(("- ", "* ")):
            lines_html.append(f"<li>{esc[2:]}</li>")
        else:
            lines_html.append(f"<p>{esc}</p>")
    doc = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; max-width: 860px; margin: 36px auto; padding: 0 24px; color: #1e293b; line-height: 1.65; background: #f8fafc; }}
  .card {{ background: #fff; padding: 32px 38px; border-radius: 14px; box-shadow: 0 6px 24px rgba(15,23,42,.07); }}
  h1, h2, h3 {{ color: #0f172a; margin-top: 1.2em; }}
  li {{ margin: 6px 0 6px 20px; }}
</style>
</head>
<body><div class="card"><h1>{html.escape(title)}</h1>{''.join(lines_html)}</div></body>
</html>"""
    target.write_text(doc, encoding="utf-8")


def export_result_file(
    folder_path: Optional[str],
    filename: str,
    fmt: str,
    content: str,
    title: str = "Báo cáo tổng hợp - GlassAgent",
) -> Dict[str, Any]:
    fmt_clean = (fmt or "docx").lower().lstrip(".")
    if folder_path and Path(folder_path).exists() and Path(folder_path).is_dir():
        out_dir = Path(folder_path)
    else:
        out_dir = Path.home() / "Documents" / "GlassAgent_Exports"
        out_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _safe_filename(filename or f"GlassAgent_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}", fmt_clean)
    target = out_dir / safe_name
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        idx_dup = 1
        while (out_dir / f"{stem}_{idx_dup}{suffix}").exists():
            idx_dup += 1
        target = out_dir / f"{stem}_{idx_dup}{suffix}" 

    if fmt_clean == "docx":
        _write_docx(target, title, content)
    elif fmt_clean == "xlsx":
        _write_xlsx(target, content)
    elif fmt_clean == "html":
        _write_html(target, title, content)
    elif fmt_clean == "csv":
        rows = _extract_table_rows(content)
        csv_lines = [",".join('"' + str(c).replace('"', '""') + '"' for c in r) for r in rows]
        target.write_text("\ufeff" + "\n".join(csv_lines), encoding="utf-8")
    else:
        target.write_text(content, encoding="utf-8")

    return {"ok": True, "name": target.name, "path": str(target), "format": fmt_clean}

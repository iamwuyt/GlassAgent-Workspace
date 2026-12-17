from __future__ import annotations

import base64
import io
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List
import xml.etree.ElementTree as ET
import zipfile
import zlib

from PIL import Image

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss",
    ".sql", ".sh", ".ps1", ".bat", ".c", ".cpp", ".h", ".java", ".go", ".rs",
    ".php", ".rb", ".ini", ".cfg", ".conf", ".env", ".log", ".tex",
}

MAX_TEXT_CHARS = 14000
MAX_INLINE_VIDEO_BYTES = 14 * 1024 * 1024  # 14 MB


def _encode_pil_jpeg(img: Image.Image, max_dim: int = 1400, quality: int = 82) -> str:
    rgb = img.convert("RGB")
    w, h = rgb.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _looks_binary(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return True
    if not head:
        return False
    if b"\x00" in head:
        return True
    ctrl = sum(1 for b in head if b < 9 or 13 < b < 32)
    return ctrl / len(head) > 0.10


def _extract_docx(path: Path) -> str:
    lines: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        for p in root.findall(".//w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            if texts:
                lines.append("".join(texts))
    return "\n".join(lines)


def _extract_xlsx(path: Path) -> str:
    out_lines: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot:
                parts = [elem.text or "" for elem in si.iter() if elem.tag.endswith("}t") or elem.tag == "t"]
                shared.append("".join(parts))

        sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        for idx, sname in enumerate(sheets[:4], 1):
            out_lines.append(f"--- Sheet {idx} ---")
            root = ET.fromstring(zf.read(sname))
            row_count = 0
            for row in root.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                vals: List[str] = []
                for c in row:
                    if not (c.tag.endswith("}c") or c.tag == "c"):
                        continue
                    ctype = c.attrib.get("t", "")
                    v_text = ""
                    for child in c:
                        if child.tag.endswith("}v") or child.tag == "v":
                            raw_v = child.text or ""
                            if ctype == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                                v_text = shared[int(raw_v)]
                            else:
                                v_text = raw_v
                        elif child.tag.endswith("}is") or child.tag == "is":
                            v_text = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t"))
                    vals.append(v_text.strip())
                if any(vals):
                    out_lines.append(" | ".join(vals))
                    row_count += 1
                    if row_count >= 120:
                        out_lines.append("...(đã rút gọn)")
                        break
    return "\n".join(out_lines)


def _extract_pptx(path: Path) -> str:
    out_lines: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        slides = sorted(
            (n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")),
            key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)) if re.search(r"(\d+)\.xml$", s) else 0,
        )
        for idx, sname in enumerate(slides, 1):
            root = ET.fromstring(zf.read(sname))
            texts = [el.text.strip() for el in root.iter() if (el.tag.endswith("}t") or el.tag == "t") and el.text and el.text.strip()]
            if texts:
                out_lines.append(f"[Slide {idx}] " + " ".join(texts))
    return "\n".join(out_lines)


def _extract_pdf(path: Path) -> str:
    # 1. Try pypdf / PyPDF2 / PyMuPDF if available
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(path))
        pages = [(p.extract_text() or "").strip() for p in reader.pages[:25]]
        text = "\n\n".join(p for p in pages if p)
        if text.strip():
            return text
    except Exception:
        pass

    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        pages = [doc[i].get_text("text").strip() for i in range(min(25, len(doc)))]
        text = "\n\n".join(p for p in pages if p)
        if text.strip():
            return text
    except Exception:
        pass

    # 2. Lightweight built-in fallback for uncompressed / FlateDecode PDF text streams
    raw = path.read_bytes()
    chunks: List[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        stream_data = m.group(1)
        try:
            decoded = zlib.decompress(stream_data)
        except Exception:
            decoded = stream_data
        for tm in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", decoded):
            try:
                s = tm.decode("utf-8", errors="ignore").replace("\\(", "(").replace("\\)", ")")
                if s.strip():
                    chunks.append(s)
            except Exception:
                pass
    return " ".join(chunks).strip()


def _extract_video_storyboard(path: Path) -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return ""
    with tempfile.TemporaryDirectory(prefix="glass_vid_") as tmpdir:
        out_pattern = str(Path(tmpdir) / "frame_%02d.jpg")
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(path),
                    "-vf",
                    "fps=1/3,scale=640:-1",
                    "-frames:v",
                    "4",
                    out_pattern,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=18,
                **({"creationflags": 0x08000000} if os.name == "nt" else {}),
            )
            frames = sorted(Path(tmpdir).glob("frame_*.jpg"))[:4]
            if not frames:
                return ""
            imgs = [Image.open(f).convert("RGB") for f in frames]
            if len(imgs) == 1:
                return _encode_pil_jpeg(imgs[0], max_dim=1280)
            w, h = imgs[0].size
            grid = Image.new("RGB", (w * 2, h * 2), (16, 20, 28))
            positions = [(0, 0), (w, 0), (0, h), (w, h)]
            for im, pos in zip(imgs, positions):
                grid.paste(im.resize((w, h)), pos)
            return _encode_pil_jpeg(grid, max_dim=1400, quality=80)
        except Exception:
            return ""


def analyze_attachment(file_path: str, file_name: str = "") -> Dict[str, Any]:
    """Silently extract text, image, or video data from a local user-attached file."""
    p = Path(file_path)
    name = file_name or p.name
    if not file_path or not p.exists() or not p.is_file():
        return {"kind": "error", "name": name, "text": f"Không tìm thấy tệp cục bộ: {name}"}

    ext = p.suffix.lower()
    size_bytes = p.stat().st_size

    try:
        if ext in IMAGE_EXTS:
            with Image.open(p) as im:
                b64 = _encode_pil_jpeg(im, max_dim=1400, quality=84)
            return {
                "kind": "image",
                "name": name,
                "image_base64": b64,
                "text": f"[Ảnh đính kèm: {name}]",
            }

        if ext in VIDEO_EXTS:
            result: Dict[str, Any] = {
                "kind": "video",
                "name": name,
                "text": f"[Video đính kèm: {name} ({size_bytes / (1024 * 1024):.1f} MB)]",
            }
            if size_bytes <= MAX_INLINE_VIDEO_BYTES:
                mime = mimetypes.guess_type(str(p))[0] or "video/mp4"
                result["media_base64"] = base64.b64encode(p.read_bytes()).decode("ascii")
                result["media_mime"] = mime
            storyboard = _extract_video_storyboard(p)
            if storyboard:
                result["image_base64"] = storyboard
            return result

        extracted = ""
        if ext == ".docx":
            extracted = _extract_docx(p)
        elif ext == ".xlsx":
            extracted = _extract_xlsx(p)
        elif ext == ".pptx":
            extracted = _extract_pptx(p)
        elif ext == ".pdf":
            extracted = _extract_pdf(p)
            if not extracted:
                extracted = "(Tệp PDF này có thể là bản scan dạng ảnh hoặc cần thư viện pypdf để đọc chữ.)"
        elif ext in TEXT_EXTS or (size_bytes < 512_000 and not _looks_binary(p)):
            extracted = p.read_text(encoding="utf-8", errors="ignore")
        else:
            extracted = f"(Định dạng {ext} chưa hỗ trợ đọc trực tiếp nội dung văn bản.)"

        extracted = extracted.strip()
        if len(extracted) > MAX_TEXT_CHARS:
            extracted = extracted[:MAX_TEXT_CHARS] + "\n...(đã rút gọn bớt phần cuối)"

        return {
            "kind": "document",
            "name": name,
            "text": extracted,
        }
    except Exception as exc:
        return {"kind": "error", "name": name, "text": f"Lỗi đọc tệp {name}: {exc}"}

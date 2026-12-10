"""Parse uploaded study materials into page/slide-aware text units, then chunk them."""
from __future__ import annotations
import io
import re
from dataclasses import dataclass
from . import config
@dataclass
class Unit:
    """A page / slide / section of a source file."""
    source: str
    label: str      # e.g. "Slide 4" or "Page 2"
    text: str
@dataclass
class Chunk:
    source: str
    label: str
    text: str
    index: int
def _pdf(name: str, data: bytes) -> list[Unit]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return [Unit(name, f"Page {i}", (p.extract_text() or "")) for i, p in enumerate(reader.pages, 1)]
def _pptx(name: str, data: bytes) -> list[Unit]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    units = []
    for i, slide in enumerate(prs.slides, 1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
        if slide.has_notes_slide:
            parts.append("Notes: " + slide.notes_slide.notes_text_frame.text)
        units.append(Unit(name, f"Slide {i}", "\n".join(parts)))
    return units
def _docx(name: str, data: bytes) -> list[Unit]:
    from docx import Document
    doc = Document(io.BytesIO(data))
    units, cur, title = [], [], "Section 1"
    n = 1
    for p in doc.paragraphs:
        if p.style.name.lower().startswith("heading") and cur:
            units.append(Unit(name, title, "\n".join(cur)))
            n += 1
            cur, title = [], f"Section {n}: {p.text.strip()[:50]}"
        cur.append(p.text)
    if cur:
        units.append(Unit(name, title, "\n".join(cur)))
    return units
def _text(name: str, data: bytes) -> list[Unit]:
    return [Unit(name, "Text", data.decode("utf-8", errors="ignore"))]
PARSERS = {".pdf": _pdf, ".pptx": _pptx, ".docx": _docx, ".txt": _text, ".md": _text}
SUPPORTED = sorted(PARSERS)
def parse_file(name: str, data: bytes) -> list[Unit]:
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in PARSERS:
        raise ValueError(f"Unsupported file type '{ext}'. Supported: {', '.join(SUPPORTED)}")
    units = PARSERS[ext](name, data)
    return [u for u in units if u.text and u.text.strip()]
def _clean(t: str) -> str:
    t = t.replace("\x00", "")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()
def chunk_units(units: list[Unit], size: int = config.CHUNK_SIZE,
                overlap: int = config.CHUNK_OVERLAP) -> list[Chunk]:
    """Split each unit on sentence boundaries; chunks never cross a slide/page, so citations stay exact."""
    chunks: list[Chunk] = []
    for u in units:
        text = _clean(u.text)
        if not text:
            continue
        sentences = re.split(r"(?<=[.!?])\s+|\n", text)
        buf = ""
        for s in sentences:
            if buf and len(buf) + len(s) + 1 > size:
                chunks.append(Chunk(u.source, u.label, buf.strip(), len(chunks)))
                buf = buf[-overlap:] if overlap else ""
            buf += (" " if buf else "") + s
        if buf.strip():
            chunks.append(Chunk(u.source, u.label, buf.strip(), len(chunks)))
    return chunks

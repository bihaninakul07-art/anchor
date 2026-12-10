"""Export generated papers to a print-ready .docx."""
from __future__ import annotations
import io
def paper_to_docx(paper: dict, answer_key: str | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    doc = Document()
    h = doc.add_heading(f"{paper['course']}", 0)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(f"{paper['exam_type']} Examination")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].bold = True
    p = doc.add_paragraph(f"Time: {paper['duration']}        Maximum Marks: {paper['total_marks']}")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    n = 1
    for s in paper["sections"]:
        doc.add_heading(s.get("title", "Section"), 2)
        if s.get("instructions"):
            i = doc.add_paragraph(s["instructions"])
            i.runs[0].italic = True
        for q in s.get("questions", []):
            para = doc.add_paragraph()
            para.add_run(f"Q{n}. ").bold = True
            para.add_run(q["text"] + "  ")
            r = para.add_run(f"[{q.get('marks', '')} marks]")
            r.bold = True
            r.font.size = Pt(10)
            n += 1
    if answer_key:
        doc.add_page_break()
        doc.add_heading("Marking Scheme (instructor copy)", 1)
        for line in answer_key.splitlines():
            doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

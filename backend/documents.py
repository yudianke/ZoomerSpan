import io
import re
from pathlib import Path

import pymupdf
from docx import Document as WordDocument
from pptx import Presentation

MAX_PAGES = 400
SUPPORTED = {".pdf", ".txt", ".md", ".docx", ".pptx"}
HEADING = re.compile(r"^(?:chapter|unit|module|section)\s+[\dIVX]+\b.*", re.I)


def extract(name, raw):
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError("Choose a PDF, DOCX, PPTX, Markdown or text document.")
    outline = []
    if suffix == ".pdf":
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) > MAX_PAGES:
                raise ValueError("Use an unlocked PDF with at most 400 pages.")
            outline = pdf.get_toc()
            pages = [
                {
                    "page": index,
                    "text": page.get_text(sort=True),
                    "figures": sum(block["type"] == 1 for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT)["blocks"]),
                }
                for index, page in enumerate(pdf, 1)
            ]
    elif suffix == ".docx":
        doc = WordDocument(io.BytesIO(raw))
        sections = [[]]
        for paragraph in doc.paragraphs:
            if paragraph.style.name.startswith("Heading 1") and sections[-1]:
                sections.append([])
            sections[-1].append(paragraph.text)
        for table in doc.tables:
            sections[-1].extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
        pages = [{"page": i, "text": "\n".join(lines), "figures": 0} for i, lines in enumerate(sections, 1)]
        outline = [[1, lines[0], i] for i, lines in enumerate(sections, 1) if lines]
    elif suffix == ".pptx":
        slides = Presentation(io.BytesIO(raw)).slides
        pages = [{"page": i, "text": "\n".join(shape.text for shape in slide.shapes if shape.has_text_frame),
                  "figures": sum(shape.shape_type == 13 for shape in slide.shapes)}
                 for i, slide in enumerate(slides, 1)]
    else:
        parts = re.split(r"\f|\n(?=(?:# |(?:Chapter|Unit|Module) \d))", raw.decode("utf-8-sig"))
        pages = [{"page": i, "text": part.strip(), "figures": 0} for i, part in enumerate(parts, 1)]
    if len(pages) > MAX_PAGES or not any(p["text"].strip() for p in pages):
        raise ValueError("Use a document with selectable text and at most 400 source sections. Scans need OCR first.")
    candidates = [(page, title) for level, title, page in outline if level == 1 and 1 <= page <= len(pages)]
    if not candidates:
        for p in pages:
            lines = [line.strip() for line in p["text"].splitlines() if line.strip()]
            if lines and (HEADING.match(lines[0]) or lines[0].startswith("# ")):
                candidates.append((p["page"], lines[0].lstrip("# ")))
    starts = dict(candidates)
    if not starts:
        step = 1 if suffix == ".pptx" else 10
        starts = {i: f"Source {i}–{min(i + step - 1, len(pages))}" for i in range(1, len(pages) + 1, step)}
    if min(starts) > 1:
        starts[1] = "Introduction"
    keys = sorted(starts)
    chapters = [{"title": starts[start], "start": start,
                 "end": keys[index + 1] - 1 if index + 1 < len(keys) else len(pages)}
                for index, start in enumerate(keys)]
    return pages, chapters

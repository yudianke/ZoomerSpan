"""CPU-bound parsing; callers must run this module in a worker thread."""
from pathlib import Path

import pymupdf

from .errors import ServiceError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 5


def parse_document(filename: str, content: bytes) -> dict:
    if len(content) > MAX_UPLOAD_BYTES:
        raise ServiceError(413, "File exceeds the 5 MiB limit.")
    if not content:
        raise ServiceError(422, "The file is empty.")
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise ServiceError(422, "The file is not a valid PDF.")
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                if pdf.needs_pass or pdf.is_repaired or not pdf.page_count:
                    raise ServiceError(422, "The PDF is damaged, encrypted, or empty.")
                count = pdf.page_count
                pages = [{"page": i + 1, "text": pdf[i].get_text().strip()}
                         for i in range(min(count, MAX_PDF_PAGES))]
        except ServiceError:
            raise
        except Exception:
            raise ServiceError(422, "The PDF could not be parsed.") from None
    elif extension == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ServiceError(422, "TXT files must contain valid UTF-8 text.") from None
        if any(ord(c) < 32 and c not in "\n\r\t" for c in text) or text.lstrip().startswith("%PDF-"):
            raise ServiceError(422, "The TXT file contains binary or unsupported content.")
        count, pages = 1, [{"page": 1, "text": text.strip()}]
    else:
        raise ServiceError(415, "Only text-based PDF and UTF-8 TXT files are supported.")
    if not any(p["text"].strip() for p in pages):
        raise ServiceError(422, "No extractable text was found in the first five pages; OCR is not supported.")
    title = next(line.strip() for p in pages for line in p["text"].splitlines() if line.strip())[:120]
    return {"title": title, "page_count": count, "truncated": count > MAX_PDF_PAGES, "pages": pages}

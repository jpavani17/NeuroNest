import re
from pathlib import Path
from typing import Dict, List, Tuple
import pymupdf


class PDFProcessingError(Exception):
    """Raised when a PDF file is invalid, encrypted, or has no extractable text."""


HYUNDAI_MODELS = [
    ("Grand i10 Nios", ["grand i10 nios", "grand i10", "nios"]),
    ("Ioniq 5", ["ioniq 5", "ioniq5"]),
    ("Ioniq 6", ["ioniq 6", "ioniq6"]),
    ("Alcazar", ["alcazar"]),
    ("Creta", ["creta"]),
    ("i20", ["i20"]),
    ("Aura", ["aura"]),
    ("Venue", ["venue"]),
    ("Verna", ["verna"]),
    ("Exter", ["exter"]),
    ("Tucson", ["tucson"]),
    ("Kona Electric", ["kona"]),
]


def infer_vehicle_model(filename: str, sample_text: str = "") -> str:
    """Infer Hyundai model name from filename or brochure text when not explicitly provided."""
    combined = f"{filename} {sample_text[:2500]}".lower()
    for canonical, keywords in HYUNDAI_MODELS:
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", combined):
                return f"Hyundai {canonical}"
    return "Hyundai General"


def _clean_text(text: str) -> str:
    """Normalize PDF whitespace while keeping paragraph and line structure readable."""
    text = text.replace("\x00", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    # Collapse runs of multiple blank lines into a single blank line
    cleaned_lines: List[str] = []
    prev_blank = False
    for line in lines:
        if not line:
            if not prev_blank:
                cleaned_lines.append("")
            prev_blank = True
        else:
            cleaned_lines.append(line)
            prev_blank = False
    return "\n".join(cleaned_lines).strip()


def extract_pages_from_pdf(file_path: Path) -> Tuple[int, List[Tuple[int, str]]]:
    """
    Validate a PDF and extract cleaned text per page.
    Returns (total_page_count, [(page_number, text), ...]).
    """
    if not file_path.exists() or file_path.stat().st_size == 0:
        raise PDFProcessingError("The uploaded PDF file is empty.")

    with open(file_path, "rb") as f:
        header = f.read(5)
    if header != b"%PDF-":
        raise PDFProcessingError("Invalid file format. The file does not have a valid PDF header.")

    try:
        doc = pymupdf.open(str(file_path))
    except Exception as exc:
        raise PDFProcessingError(f"Could not open PDF file: {exc}") from exc

    try:
        if doc.is_encrypted:
            raise PDFProcessingError(
                "This PDF is password-protected or encrypted. Please upload an unlocked brochure PDF."
            )

        total_pages = len(doc)
        if total_pages == 0:
            raise PDFProcessingError("The PDF file contains zero pages.")

        pages: List[Tuple[int, str]] = []
        for idx in range(total_pages):
            raw_text = doc[idx].get_text("text") or ""
            cleaned = _clean_text(raw_text)
            if cleaned:
                pages.append((idx + 1, cleaned))

        if not pages:
            raise PDFProcessingError(
                "No readable text could be extracted from this PDF. "
                "Scanned image-only or blank PDFs are not supported."
            )

        return total_pages, pages
    finally:
        doc.close()


def chunk_pages(
    pages: List[Tuple[int, str]],
    chunk_size: int = 900,
    chunk_overlap: int = 160,
) -> List[Dict]:
    """
    Split extracted page text into overlapping chunks while keeping page numbers intact.
    """
    chunks: List[Dict] = []
    chunk_counter = 0

    for page_number, page_text in pages:
        if len(page_text) <= chunk_size:
            chunks.append(
                {
                    "page_number": page_number,
                    "chunk_index": chunk_counter,
                    "text": page_text,
                }
            )
            chunk_counter += 1
            continue

        start = 0
        text_len = len(page_text)
        while start < text_len:
            end = min(start + chunk_size, text_len)
            if end < text_len:
                # Try to break at a newline or sentence/word boundary
                newline_pos = page_text.rfind("\n", start + int(chunk_size * 0.5), end)
                period_pos = page_text.rfind(". ", start + int(chunk_size * 0.5), end)
                space_pos = page_text.rfind(" ", start + int(chunk_size * 0.5), end)
                if newline_pos != -1:
                    end = newline_pos + 1
                elif period_pos != -1:
                    end = period_pos + 1
                elif space_pos != -1:
                    end = space_pos + 1

            piece = page_text[start:end].strip()
            if piece:
                chunks.append(
                    {
                        "page_number": page_number,
                        "chunk_index": chunk_counter,
                        "text": piece,
                    }
                )
                chunk_counter += 1

            if end >= text_len:
                break
            start = max(end - chunk_overlap, start + 1)

    return chunks

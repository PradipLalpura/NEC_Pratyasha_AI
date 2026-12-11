"""Incremental, Canva-PDF-aware multi-format ingestion pipeline."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from pathlib import Path
from typing import Any

import pymupdf  # PyMuPDF
import httpx
import pymupdf4llm

from app.config import (
    CASES_DIR,
    COMPENDIUM_PATH,
    ECELL_DIR,
    LLAMA_SERVER_URL,
    MANIFEST_PATH,
    OCR_CACHE_DIR,
    OLLAMA_OCR_MODEL,
    OLLAMA_URL,
)

SUPPORTED_EXTS = {".md", ".txt", ".pdf", ".pptx", ".docx", ".xlsx", ".csv", ".html"}
_INGEST_LOCK = threading.Lock()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _infer_source_type(path: Path, breadcrumb: str = "") -> str:
    norm = str(path).replace("\\", "/").lower()
    crumb_low = breadcrumb.lower()
    if "/ecell/" in norm or "eureka" in norm or "part a: e-cell sit" in crumb_low:
        return "ecell"
    if "sector 5: global" in crumb_low or "sector 6: global" in crumb_low or "global" in norm:
        return "global_case"
    if "/cases/" in norm or "part b:" in crumb_low:
        return "indian_case"
    if "/ocr_cache/" in norm:
        return "ocr_cache"
    return "user_upload"


def _split_oversized_text(body: str, max_words: int = 340) -> list[str]:
    """Split large blocks cleanly on paragraphs, or single lines for dense bullet lists."""
    paragraphs = re.split(r"\n\s*\n", body)
    units: list[str] = []
    for para in paragraphs:
        if len(para.split()) <= max_words:
            units.append(para)
        else:
            # Break long unbroken lists or multi-line sections line by line
            units.extend(line for line in para.splitlines() if line.strip())

    pieces: list[str] = []
    cur: list[str] = []
    cur_words = 0
    for unit in units:
        uw = len(unit.split())
        if cur and cur_words + uw > max_words:
            pieces.append("\n\n".join(cur).strip())
            if uw <= 75 and "|" not in unit:
                cur = [unit]
                cur_words = uw
            else:
                cur = []
                cur_words = 0
        cur.append(unit)
        cur_words += uw

    if cur:
        pieces.append("\n\n".join(cur).strip())
    return [p for p in pieces if p]


def chunk_markdown(text: str, filename: str, doc_id: str, base_path: Path) -> list[dict[str, Any]]:
    """Split Markdown by H1-H4 headers into <=350-word self-contained chunks."""
    lines = text.splitlines()
    h1 = filename
    h2 = ""
    h3 = ""
    h4 = ""
    blocks: list[tuple[str, str]] = []
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            crumb_parts = [p for p in (h1, h2, h3, h4) if p]
            blocks.append((" > ".join(crumb_parts), body))
        buf.clear()

    for line in lines:
        if line.startswith("# "):
            flush()
            h1 = line[2:].strip()
            h2 = h3 = h4 = ""
        elif line.startswith("## "):
            flush()
            h2 = line[3:].strip()
            h3 = h4 = ""
        elif line.startswith("### "):
            flush()
            h3 = line[4:].strip()
            h4 = ""
        elif line.startswith("#### "):
            flush()
            h4 = line[5:].strip()
        else:
            buf.append(line)
    flush()

    chunks: list[dict[str, Any]] = []
    chunk_idx = 0

    for crumb, body in blocks:
        pieces = [body] if len(body.split()) <= 340 else _split_oversized_text(body, max_words=340)
        for sub_body in pieces:
            if len(sub_body.split()) < 4 and len(blocks) > 1:
                continue
            chunk_idx += 1
            src_type = _infer_source_type(base_path, crumb)
            tagged = f"[{crumb}]\n{sub_body}"
            chunks.append(
                {
                    "chunk_id": f"{doc_id}_{chunk_idx:04d}",
                    "doc_id": doc_id,
                    "filename": filename,
                    "source_type": src_type,
                    "breadcrumb": crumb,
                    "text": tagged,
                    "word_count": len(tagged.split()),
                }
            )

    return chunks


def _try_vlm_ocr_image(png_bytes: bytes, page_label: str) -> str:
    """Attempt visual extraction via local llama-server or Ollama GLM-OCR."""
    b64 = base64.b64encode(png_bytes).decode("ascii")
    prompt = (
        f"Extract all visible text, tables, metrics, headings, and poster details from {page_label}. "
        "Output clean Markdown preserving every exact number and name."
    )

    # 1. Try active llama-server multimodal endpoint
    try:
        resp = httpx.post(
            f"{LLAMA_SERVER_URL}/v1/chat/completions",
            json={
                "model": "pratyasha-local",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                        ],
                    }
                ],
                "max_tokens": 900,
                "temperature": 0.1,
                "chat_template_kwargs": {"enable_thinking": False},
            },
            timeout=45.0,
        )
        if resp.status_code == 200:
            msg = resp.json()["choices"][0]["message"]
            txt = (msg.get("content") or msg.get("reasoning_content") or "").strip()
            if txt:
                return txt
    except Exception:
        pass

    # 2. Try Ollama GLM-OCR fallback if running
    try:
        resp = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": OLLAMA_OCR_MODEL,
                "messages": [{"role": "user", "content": "Text Recognition:", "images": [b64]}],
                "stream": False,
            },
            timeout=45.0,
        )
        if resp.status_code == 200:
            msg = resp.json().get("message", {})
            txt = (msg.get("content") or msg.get("thinking") or "").strip()
            if txt:
                return txt
    except Exception:
        pass

    return ""


def _extract_pdf_markdown(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract PDF using PyMuPDF4LLM + Canva visual-page VLM fallback."""
    # Optional Docling fast check only if already installed by user
    pages_md = pymupdf4llm.to_markdown(str(path), page_chunks=True)
    doc = pymupdf.open(str(path))
    parts: list[str] = [f"# {path.stem}"]
    ocr_pages: list[int] = []
    pending_ocr_pages: list[int] = []

    try:
        for i, page in enumerate(doc):
            pnum = i + 1
            extracted = ""
            if i < len(pages_md):
                extracted = (pages_md[i].get("text") or "").strip()
            if not extracted:
                extracted = page.get_text("text").strip()

            page_area = max(page.rect.width * page.rect.height, 1.0)
            img_area = 0.0
            for img in page.get_images(full=True):
                try:
                    for rect in page.get_image_rects(img[0]):
                        img_area += rect.width * rect.height
                except Exception:
                    pass
            image_ratio = img_area / page_area

            needs_ocr = len(extracted) < 80 or image_ratio > 0.60
            vlm_text = ""
            if needs_ocr:
                cache_md = OCR_CACHE_DIR / f"{path.stem}_p{pnum}.md"
                if cache_md.is_file():
                    vlm_text = cache_md.read_text(encoding="utf-8").strip()
                else:
                    pix = page.get_pixmap(dpi=180)
                    vlm_text = _try_vlm_ocr_image(pix.tobytes("png"), f"{path.name} page {pnum}")
                    if vlm_text:
                        cache_md.write_text(vlm_text, encoding="utf-8")

                if vlm_text:
                    ocr_pages.append(pnum)
                else:
                    pending_ocr_pages.append(pnum)

            combined = extracted
            if vlm_text and vlm_text not in extracted:
                combined = f"{extracted}\n\n[Visual OCR Extract Page {pnum}]\n{vlm_text}".strip()
            if combined:
                parts.append(f"## Page {pnum}\n\n{combined}")
    finally:
        doc.close()

    return "\n\n".join(parts), {
        "total_pages": len(pages_md),
        "ocr_pages": ocr_pages,
        "pending_ocr_pages": pending_ocr_pages,
    }


def _extract_pptx_markdown(path: Path) -> str:
    from pptx import Presentation

    prs = Presentation(str(path))
    parts = [f"# {path.stem}"]
    for idx, slide in enumerate(prs.slides, start=1):
        title = ""
        lines: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                if not txt:
                    continue
                if shape == slide.shapes.title and not title:
                    title = txt
                else:
                    lines.append(txt)
            if shape.has_table:
                rows = []
                for r in shape.table.rows:
                    rows.append([c.text.strip().replace("\n", " ") for c in r.cells])
                if rows:
                    header = "| " + " | ".join(rows[0]) + " |"
                    sep = "| " + " | ".join(["---"] * len(rows[0])) + " |"
                    body = "\n".join("| " + " | ".join(r) + " |" for r in rows[1:])
                    lines.append("\n".join([header, sep, body]))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"Speaker Notes: {notes}")
        heading = f"## Slide {idx}: {title}" if title else f"## Slide {idx}"
        if lines:
            parts.append(f"{heading}\n\n" + "\n\n".join(lines))
    return "\n\n".join(parts)


def _extract_docx_markdown(path: Path) -> str:
    import docx

    d = docx.Document(str(path))
    parts = [f"# {path.stem}"]
    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        style = (p.style.name or "").lower() if p.style else ""
        if "heading 1" in style:
            parts.append(f"## {t}")
        elif "heading 2" in style or "heading 3" in style:
            parts.append(f"### {t}")
        else:
            parts.append(t)
    for tbl in d.tables:
        rows = [[c.text.strip().replace("\n", " ") for c in r.cells] for r in tbl.rows]
        if rows:
            header = "| " + " | ".join(rows[0]) + " |"
            sep = "| " + " | ".join(["---"] * len(rows[0])) + " |"
            body = "\n".join("| " + " | ".join(r) + " |" for r in rows[1:])
            parts.append("\n".join([header, sep, body]))
    return "\n\n".join(parts)


def extract_file_to_markdown(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract supported document file to clean Markdown text."""
    ext = path.suffix.lower()
    meta: dict[str, Any] = {"ext": ext}
    if ext in {".md", ".txt", ".csv"}:
        return path.read_text(encoding="utf-8", errors="replace"), meta
    if ext == ".pdf":
        return _extract_pdf_markdown(path)
    if ext == ".pptx":
        return _extract_pptx_markdown(path), meta
    if ext == ".docx":
        return _extract_docx_markdown(path), meta

    # MarkItDown fallback for .xlsx, .html, etc.
    from markitdown import MarkItDown

    md = MarkItDown()
    res = md.convert(str(path))
    return (res.text_content or ""), meta


def discover_corpus_files() -> list[Path]:
    """Collect root compendium and all supported files in data/ecell & data/cases."""
    files: list[Path] = []
    if COMPENDIUM_PATH.is_file():
        files.append(COMPENDIUM_PATH)
    for base in (ECELL_DIR, CASES_DIR):
        if base.is_dir():
            for p in sorted(base.rglob("*")):
                if (
                    p.is_file()
                    and p.suffix.lower() in SUPPORTED_EXTS
                    and not p.name.startswith("DROP_")
                ):
                    files.append(p)
    return files


def load_manifest() -> dict[str, Any]:
    if MANIFEST_PATH.is_file():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"files": {}}


def save_manifest(manifest: dict[str, Any]) -> None:
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def ingest_corpus(force: bool = False) -> dict[str, Any]:
    """Incrementally extract, chunk, embed, and store all knowledge files in LanceDB."""
    from app.rag import get_rag_engine

    with _INGEST_LOCK:
        rag = get_rag_engine()
        manifest = {"files": {}} if force else load_manifest()
        known = manifest.get("files", {})
        files = discover_corpus_files()

        added_files: list[str] = []
        skipped_files: list[str] = []
        errors: list[dict[str, str]] = []
        ocr_pending: dict[str, list[int]] = {}
        total_new_chunks = 0

        for fpath in files:
            key = str(fpath.resolve())
            try:
                fhash = _sha256_file(fpath)
                doc_id = re.sub(r"[^A-Za-z0-9_]+", "_", fpath.stem).upper()[:36]
                if not force and key in known and known[key].get("sha256") == fhash and rag.table_exists():
                    skipped_files.append(fpath.name)
                    continue

                md_text, meta = extract_file_to_markdown(fpath)
                if meta.get("pending_ocr_pages"):
                    ocr_pending[fpath.name] = meta["pending_ocr_pages"]

                chunks = chunk_markdown(md_text, fpath.name, doc_id, fpath)
                if chunks:
                    rag.upsert_document_chunks(doc_id, chunks)
                    total_new_chunks += len(chunks)
                known[key] = {
                    "filename": fpath.name,
                    "doc_id": doc_id,
                    "sha256": fhash,
                    "chunks": len(chunks),
                    "meta": meta,
                }
                added_files.append(fpath.name)
            except Exception as exc:
                errors.append({"file": fpath.name, "error": str(exc)})

        if added_files or force:
            rag.rebuild_fts_index()

        manifest["files"] = known
        save_manifest(manifest)

        return {
            "ok": len(errors) == 0,
            "indexed_files": added_files,
            "unchanged_files": skipped_files,
            "new_chunks_added": total_new_chunks,
            "total_chunks": rag.count_chunks(),
            "ocr_pending": ocr_pending,
            "errors": errors,
        }

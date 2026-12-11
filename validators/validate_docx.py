"""Pure-Python OOXML validator and ZIP directory cleaner for generated .docx files.

Implements Anthropics docx skill checks without requiring LibreOffice or Poppler:
1. Strips directory-only entries ('*/') from the ZIP archive so desktop Word & Google Docs accept it.
2. Verifies required OOXML parts exist ([Content_Types].xml, _rels/.rels, word/document.xml).
3. Parses every XML and .rels file with xml.etree.ElementTree to detect corruption.
4. Confirms non-empty paragraph text and validates w:tblGrid + w:tcW on every table.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REQUIRED_PARTS = {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}


def strip_zip_dir_entries(docx_path: Path) -> int:
    """Remove folder entries ending with '/' from a .docx archive in-place."""
    removed = 0
    with zipfile.ZipFile(docx_path, "r") as zin:
        infos = zin.infolist()
        has_dirs = any(info.filename.endswith("/") for info in infos)
        if not has_dirs:
            return 0
        fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=str(docx_path.parent))
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp_name, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for info in infos:
                    if info.filename.endswith("/"):
                        removed += 1
                        continue
                    zout.writestr(info, zin.read(info.filename))
            shutil.move(tmp_name, str(docx_path))
        finally:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
    return removed


def validate_docx(docx_path: str | Path) -> dict:
    """Validate OOXML structure, tables, text presence, and image parts."""
    path = Path(docx_path)
    if not path.is_file():
        return {"ok": False, "errors": [f"File not found: {path}"], "stats": {}}

    stripped = strip_zip_dir_entries(path)
    errors: list[str] = []
    stats = {"zip_dirs_stripped": stripped, "paragraphs": 0, "tables": 0, "media_files": 0}

    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            missing = REQUIRED_PARTS - names
            if missing:
                errors.append(f"Missing required OOXML parts: {sorted(missing)}")

            for name in names:
                if name.endswith((".xml", ".rels")):
                    try:
                        ET.fromstring(zf.read(name))
                    except ET.ParseError as exc:
                        errors.append(f"Malformed XML in {name}: {exc}")

            if "word/document.xml" in names:
                doc_root = ET.fromstring(zf.read("word/document.xml"))
                paragraphs = doc_root.findall(f".//{W_NS}p")
                texts = [t.text for t in doc_root.findall(f".//{W_NS}t") if t.text and t.text.strip()]
                tables = doc_root.findall(f".//{W_NS}tbl")
                stats["paragraphs"] = len(paragraphs)
                stats["tables"] = len(tables)
                stats["non_empty_runs"] = len(texts)

                if not texts:
                    errors.append("word/document.xml contains zero visible text runs.")

                for idx, tbl in enumerate(tables, start=1):
                    if tbl.find(f"{W_NS}tblGrid") is None:
                        errors.append(f"Table #{idx} missing <w:tblGrid>.")
                    for cell in tbl.findall(f".//{W_NS}tc"):
                        if cell.find(f".//{W_NS}tcW") is None:
                            errors.append(f"Table #{idx} contains a cell missing <w:tcW> DXA width.")
                            break

            stats["media_files"] = sum(1 for n in names if n.startswith("word/media/"))
    except zipfile.BadZipFile as exc:
        errors.append(f"Corrupt ZIP archive: {exc}")

    return {"ok": len(errors) == 0, "errors": errors, "stats": stats}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python validate_docx.py <path-to-file.docx>")
        sys.exit(2)
    import json

    result = validate_docx(sys.argv[1])
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["ok"] else 1)

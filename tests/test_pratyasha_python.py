"""Python unit tests for Pratyasha AI (runnable once .venv is provisioned by start.bat)."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.config import select_vram_tier
from app.docx_service import markdown_to_fallback_spec
from app.ingest import chunk_markdown
from app.llm import ThinkTagSplitter
from validators.validate_docx import strip_zip_dir_entries, validate_docx


class TestPratyashaPython(unittest.TestCase):
    def test_vram_tier_selection(self) -> None:
        self.assertEqual(select_vram_tier(5500)["tier"], "A")
        self.assertEqual(select_vram_tier(3600)["tier"], "B")
        self.assertEqual(select_vram_tier(2400)["tier"], "C")

    def test_chunk_markdown_preserves_headers_and_tables(self) -> None:
        md = (
            "# Compendium\n\n"
            "## Part A: E-Cell SIT\n\n"
            "### Think Fusion 2024\n\n"
            "Think Fusion ran on November 23, 2024 with a ₹20,500 budget.\n\n"
            "| Item | Cost |\n| --- | --- |\n| Snacks | ₹6,500 |\n"
        )
        chunks = chunk_markdown(md, "compendium.md", "COMP", Path("data/ecell/compendium.md"))
        self.assertGreaterEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["source_type"], "ecell")
        self.assertIn("Think Fusion 2024", chunks[0]["breadcrumb"])
        self.assertIn("₹20,500", chunks[0]["text"])

    def test_think_tag_splitter_handles_split_chunks(self) -> None:
        splitter = ThinkTagSplitter()
        chunks = ["<thi", "nk>internal", " step</thi", "nk>Final ", "answer."]
        events = []
        for c in chunks:
            events.extend(splitter.feed(c))
        events.extend(splitter.flush())
        thinking = "".join(t for k, t in events if k == "thinking")
        content = "".join(t for k, t in events if k == "content")
        self.assertEqual(thinking, "internal step")
        self.assertEqual(content, "Final answer.")

    def test_markdown_to_fallback_spec_parses_tables(self) -> None:
        md = "## Pricing\n\nDirect paragraph.\n\n| Firm | Rev |\n| --- | --- |\n| Ather | ₹3,823 Cr |\n"
        spec = markdown_to_fallback_spec(md, title="EV Brief")
        self.assertEqual(spec["title"], "EV Brief")
        self.assertEqual(spec["sections"][0]["table"]["rows"][0], ["Ather", "₹3,823 Cr"])

    def test_validate_docx_strips_dir_entries_and_checks_xml(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.docx"
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("word/", b"")
                zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
                zf.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships/>')
                zf.writestr(
                    "word/document.xml",
                    '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    "<w:body><w:p><w:r><w:t>Hello NEC</w:t></w:r></w:p></w:body></w:document>",
                )
            removed = strip_zip_dir_entries(p)
            self.assertEqual(removed, 1)
            res = validate_docx(p)
            self.assertTrue(res["ok"], res["errors"])


if __name__ == "__main__":
    unittest.main()

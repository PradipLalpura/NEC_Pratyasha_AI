"""Executive DOCX generation service bridging LLM JSON planning, charts, Node docx-js, and OOXML validation."""

from __future__ import annotations

import json
import re
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.charts import render_chart_png
from app.config import CACHE_DIR, DOCX_ENGINE_SCRIPT, EXPORTS_DIR, PROMPTS_DIR
from app.llm import complete_llm_text, detect_llm_status
from validators.validate_docx import validate_docx


def markdown_to_fallback_spec(
    markdown_text: str,
    title: str = "Pratyasha AI Strategy Brief",
    doc_type: str = "Executive Brief",
    page_size: str = "letter",
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic fallback converter when LLM JSON planning is offline or unavailable."""
    lines = markdown_text.splitlines()
    sections: list[dict[str, Any]] = []
    cur_sec: dict[str, Any] = {"heading": "Analysis & Findings", "level": 1, "paragraphs": [], "bullets": []}

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("# "):
            if title == "Pratyasha AI Strategy Brief":
                title = line[2:].strip()[:85]
        elif line.startswith("## ") or line.startswith("### "):
            if cur_sec["paragraphs"] or cur_sec["bullets"] or cur_sec.get("table"):
                sections.append(cur_sec)
            lvl = 1 if line.startswith("## ") else 2
            cur_sec = {"heading": line.lstrip("#").strip(), "level": lvl, "paragraphs": [], "bullets": []}
        elif line.startswith("|") and i + 1 < len(lines) and "|" in lines[i + 1] and "---" in lines[i + 1]:
            # Parse Markdown table
            headers = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                while len(row_cells) < len(headers):
                    row_cells.append("")
                rows.append(row_cells[: len(headers)])
                i += 1
            cur_sec["table"] = {"headers": headers, "rows": rows}
            continue
        elif re.match(r"^\s*[-*]\s+", line):
            cur_sec["bullets"].append(re.sub(r"^\s*[-*]\s+", "", line).replace("**", "").strip())
        elif line.strip():
            clean = line.replace("**", "").strip()
            cur_sec["paragraphs"].append(clean)
        i += 1

    if cur_sec["paragraphs"] or cur_sec["bullets"] or cur_sec.get("table"):
        sections.append(cur_sec)

    first_para = ""
    for s in sections:
        if s["paragraphs"]:
            first_para = s["paragraphs"][0]
            break

    citations = [
        {"id": c.get("chunk_id", "RAG"), "origin": c.get("filename", "Knowledge Base"), "status": "RAG Verified"}
        for c in (sources or [])
    ]

    return {
        "title": title,
        "subtitle": "Prepared via Pratyasha AI Local Strategy Workbench (E-Cell SIT)",
        "doc_type": doc_type,
        "page_size": page_size,
        "metadata": {"date": datetime.now().strftime("%Y-%m-%d"), "organization": "Pratyasha AI | E-Cell SIT"},
        "executive_verdict": first_para or "Grounded strategy summary generated from verified local knowledge.",
        "kpis": [],
        "sections": sections or [{"heading": "Summary", "level": 1, "paragraphs": [markdown_text]}],
        "charts": [],
        "citations": citations,
    }


def _extract_json_block(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


async def generate_docx_report(
    content_markdown: str,
    title: str = "Pratyasha AI Executive Brief",
    doc_type: str = "Executive Brief",
    page_size: str = "letter",
    sources: list[dict[str, Any]] | None = None,
    use_llm_planner: bool = True,
) -> dict[str, Any]:
    """Plan JSON spec, render charts, invoke dolanmiu/docx builder, and run OOXML validation."""
    spec: dict[str, Any] | None = None

    if use_llm_planner:
        status = await detect_llm_status()
        if status.get("active_backend"):
            planner_prompt = (PROMPTS_DIR / "docx_planner.txt").read_text(encoding="utf-8")
            src_summary = json.dumps(
                [{"id": s.get("chunk_id"), "origin": s.get("filename")} for s in (sources or [])]
            )
            user_msg = (
                f"Document Type: {doc_type}\n"
                f"Suggested Title: {title}\n"
                f"Page Size: {page_size}\n"
                f"Available Citations: {src_summary}\n\n"
                f"SOURCE ANALYSIS TO FORMAT:\n{content_markdown}"
            )
            try:
                raw_json = await complete_llm_text(
                    messages=[
                        {"role": "system", "content": planner_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    mode="sprint",
                    max_tokens=1800,
                    temperature=0.1,
                )
                spec = _extract_json_block(raw_json)
            except Exception:
                spec = None

    if spec is None:
        spec = markdown_to_fallback_spec(
            content_markdown,
            title=title,
            doc_type=doc_type,
            page_size=page_size,
            sources=sources,
        )

    spec["page_size"] = page_size
    spec.setdefault("metadata", {"date": datetime.now().strftime("%Y-%m-%d"), "organization": "Pratyasha AI | E-Cell SIT"})

    # Render charts from chart_specs if present
    rendered_charts: list[dict[str, Any]] = []
    for ch in spec.get("chart_specs") or []:
        png_path = render_chart_png(ch)
        if png_path and png_path.is_file():
            rendered_charts.append(
                {
                    "path": str(png_path),
                    "title": ch.get("title", ""),
                    "caption": ch.get("caption", ""),
                    "width_in": 6.3,
                    "height_in": 3.35,
                }
            )
    if rendered_charts:
        spec["charts"] = rendered_charts

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", spec.get("title", "Pratyasha_Brief")).strip("_")[:48]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_filename = f"{safe_slug}_{stamp}.docx"
    out_path = EXPORTS_DIR / out_filename

    spec_path = CACHE_DIR / "tmp" / f"spec_{uuid.uuid4().hex[:10]}.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    proc = subprocess.run(
        ["node", str(DOCX_ENGINE_SCRIPT), str(spec_path), str(out_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"DOCX builder failed: {proc.stderr or proc.stdout}")

    validation = validate_docx(out_path)
    return {
        "ok": validation["ok"],
        "filename": out_filename,
        "download_url": f"/api/exports/{out_filename}",
        "bytes": out_path.stat().st_size,
        "charts_embedded": len(rendered_charts),
        "validation": validation,
    }

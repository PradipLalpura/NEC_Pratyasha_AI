"""FastAPI entry server for Pratyasha AI Workbench."""

from __future__ import annotations

import asyncio
import json
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import (
    AUDIT_SCRIPT,
    CASES_DIR,
    ECELL_DIR,
    EXPORTS_DIR,
    STATIC_DIR,
    probe_system_telemetry,
)
from app.docx_service import generate_docx_report
from app.ingest import SUPPORTED_EXTS, ingest_corpus
from app.llm import complete_llm_text, detect_llm_status, stream_llm_chat
from app.prompts.playbooks import PLAYBOOKS, build_system_prompt
from app.rag import get_rag_engine

_INDEX_STATUS: dict[str, Any] = {"running": False, "last_result": None}


def run_node_audit(text: str, baseline: str | None = None) -> dict[str, Any]:
    """Run deterministic Node v26 anti-slop & Indian fact-diff audit (<15 ms)."""
    try:
        payload = json.dumps({"text": text, "baseline": baseline})
        proc = subprocess.run(
            ["node", str(AUDIT_SCRIPT), "--json"],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout.strip())
    except Exception as exc:
        return {"score": -1, "verdict": "Audit error", "error": str(exc)}
    return {"score": -1, "verdict": "Audit unavailable"}


async def _background_initial_ingest() -> None:
    _INDEX_STATUS["running"] = True
    try:
        rag = get_rag_engine()
        await asyncio.to_thread(rag._ensure_models)
        res = await asyncio.to_thread(ingest_corpus, False)
        _INDEX_STATUS["last_result"] = res
    except Exception as exc:
        _INDEX_STATUS["last_result"] = {"ok": False, "error": str(exc)}
    finally:
        _INDEX_STATUS["running"] = False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    asyncio.create_task(_background_initial_ingest())
    yield


app = FastAPI(title="Pratyasha AI Workbench", version="1.0.0", lifespan=lifespan)


class RagSearchRequest(BaseModel):
    query: str
    scope: str = "all"
    top_k: int = 8


class AuditRequest(BaseModel):
    text: str
    baseline: str | None = None


class DocxExportRequest(BaseModel):
    content: str
    title: str = "Pratyasha AI Executive Brief"
    doc_type: str = "Executive Brief"
    page_size: str = "letter"
    sources: list[dict[str, Any]] = []
    use_llm_planner: bool = True


@app.get("/")
async def index_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    rag = get_rag_engine()
    telemetry = probe_system_telemetry()
    llm_status = await detect_llm_status()
    return {
        "brand": "Pratyasha AI",
        "telemetry": telemetry,
        "llm": llm_status,
        "rag": {
            "chunks": rag.count_chunks(),
            "indexing": _INDEX_STATUS["running"],
            "last_ingest": _INDEX_STATUS["last_result"],
        },
        "playbooks": [{"id": k, "label": v["label"], "mode": v["mode"]} for k, v in PLAYBOOKS.items()],
    }


@app.post("/api/rag/search")
async def rag_search(req: RagSearchRequest) -> dict[str, Any]:
    rag = get_rag_engine()
    return await asyncio.to_thread(rag.search, req.query, req.scope, req.top_k)


@app.get("/api/sources")
async def list_sources() -> dict[str, Any]:
    rag = get_rag_engine()
    docs = await asyncio.to_thread(rag.list_documents)
    return {"documents": docs, "total_chunks": rag.count_chunks()}


@app.get("/api/sources/chunk/{chunk_id}")
async def get_source_chunk(chunk_id: str) -> dict[str, Any]:
    rag = get_rag_engine()
    item = await asyncio.to_thread(rag.get_chunk, chunk_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Chunk '{chunk_id}' not found.")
    return item


@app.post("/api/ingest")
async def trigger_ingest(force: bool = False) -> dict[str, Any]:
    _INDEX_STATUS["running"] = True
    try:
        res = await asyncio.to_thread(ingest_corpus, force)
        _INDEX_STATUS["last_result"] = res
        return res
    finally:
        _INDEX_STATUS["running"] = False


@app.post("/api/upload")
async def upload_exhibit(file: UploadFile = File(...), target: str = Form("cases")) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in SUPPORTED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type {suffix}. Supported: {sorted(SUPPORTED_EXTS)}")
    dest_dir = ECELL_DIR if target == "ecell" else CASES_DIR
    dest_path = dest_dir / Path(file.filename).name
    data = await file.read()
    dest_path.write_bytes(data)
    res = await asyncio.to_thread(ingest_corpus, False)
    _INDEX_STATUS["last_result"] = res
    return {"uploaded": dest_path.name, "folder": target, "ingest": res}


@app.post("/api/audit")
async def audit_text(req: AuditRequest) -> dict[str, Any]:
    return await asyncio.to_thread(run_node_audit, req.text, req.baseline)


@app.post("/api/chat/stream")
async def chat_stream(
    prompt: str = Form(...),
    playbook: str = Form("sprint_qa"),
    mode: str = Form("sprint"),
    scope: str = Form("all"),
    backend: str = Form("auto"),
    history: str = Form("[]"),
    image: UploadFile | None = File(None),
) -> StreamingResponse:
    img_bytes = await image.read() if image else None
    try:
        parsed_history = json.loads(history)
        if not isinstance(parsed_history, list):
            parsed_history = []
    except Exception:
        parsed_history = []

    async def event_stream():
        rag = get_rag_engine()
        rag_res = await asyncio.to_thread(rag.search, prompt, scope, 6, 1750)
        chunks = rag_res.get("chunks", [])
        yield f"data: {json.dumps({'type': 'sources', 'chunks': chunks, 'rag_ms': rag_res.get('latency_ms', 0)})}\n\n"

        effective_playbook = "image_extract" if img_bytes and playbook == "sprint_qa" else playbook
        sys_prompt = build_system_prompt(effective_playbook)

        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        for turn in parsed_history[-6:]:
            if isinstance(turn, dict) and turn.get("role") in ("user", "assistant") and turn.get("content"):
                messages.append({"role": turn["role"], "content": str(turn["content"])[:2500]})

        xml_ctx = rag_res.get("xml_context", "")
        augmented_user = (
            f"RETRIEVED KNOWLEDGE BASE SOURCES:\n{xml_ctx}\n\nUSER QUERY:\n{prompt}"
            if xml_ctx
            else f"USER QUERY (No matching RAG chunks returned):\n{prompt}"
        )
        messages.append({"role": "user", "content": augmented_user})

        full_content: list[str] = []
        async for ev in stream_llm_chat(
            messages=messages,
            mode=mode,
            backend_preference=backend,
            image_bytes=img_bytes,
            max_tokens=600 if img_bytes else (2000 if mode == "deep" else 950),
            temperature=0.2,
        ):
            if ev["type"] == "content":
                full_content.append(ev["delta"])
            yield f"data: {json.dumps(ev)}\n\n"

        final_text = "".join(full_content).strip()
        if final_text:
            baseline = prompt if effective_playbook == "humanizer" else None
            audit = await asyncio.to_thread(run_node_audit, final_text, baseline)

            # Automatic fact-locked anti-slop polish if tells or high AI-score appeared
            if (audit.get("tell_count", 0) > 0 or audit.get("score", 0) > 20) and effective_playbook != "image_extract":
                tells_summary = ", ".join(f"{t['match']} ({t['suggestion']})" for t in (audit.get("tells") or [])[:8])
                polish_prompt = (
                    "Rewrite the draft below so it has ZERO AI tells, ZERO em/en dashes, and plain human cadence. "
                    "CRITICAL RULE: Keep EVERY single number, currency figure, date, percentage, team name, [S1]/[S2] citation, [IMAGE] tag, and [ASSUMPTION] tag unchanged. "
                    "Replace words like 'leverage', 'over-leveraging', 'crucial', or 'highlights' with plain words like 'use', 'over-borrowing', 'key', or 'shows'.\n"
                    f"Flagged tells to fix: {tells_summary or 'improve sentence-length variety and cut filler'}.\n"
                    "Return ONLY the revised answer, with no intro chatter.\n\n"
                    f"DRAFT:\n{final_text}"
                )
                try:
                    polished = await complete_llm_text(
                        messages=[
                            {"role": "system", "content": build_system_prompt("humanizer")},
                            {"role": "user", "content": polish_prompt},
                        ],
                        mode="sprint",
                        max_tokens=1300,
                        temperature=0.15,
                    )
                    if polished and polished.count("[ASSUMPTION]") >= final_text.count("[ASSUMPTION]"):
                        polished_audit = await asyncio.to_thread(run_node_audit, polished, final_text)
                        if polished_audit.get("facts_preserved") and (
                            polished_audit.get("tell_count", 99) <= audit.get("tell_count", 99)
                            and polished_audit.get("score", 100) <= audit.get("score", 100)
                        ):
                            final_text = polished
                            audit = polished_audit
                            yield f"data: {json.dumps({'type': 'polished', 'content': final_text})}\n\n"
                except Exception:
                    pass

            yield f"data: {json.dumps({'type': 'audit', 'audit': audit})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/export/docx")
async def export_docx(req: DocxExportRequest) -> dict[str, Any]:
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty.")
    try:
        return await generate_docx_report(
            content_markdown=req.content,
            title=req.title,
            doc_type=req.doc_type,
            page_size=req.page_size,
            sources=req.sources,
            use_llm_planner=req.use_llm_planner,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/exports")
async def list_exports() -> dict[str, Any]:
    files = []
    for p in sorted(EXPORTS_DIR.glob("*.docx"), key=lambda x: x.stat().st_mtime, reverse=True):
        files.append({"filename": p.name, "bytes": p.stat().st_size, "download_url": f"/api/exports/{p.name}"})
    return {"exports": files}


@app.get("/api/exports/{filename}")
async def download_export(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    target = EXPORTS_DIR / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Export file not found.")
    return FileResponse(
        target,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=safe_name,
    )


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

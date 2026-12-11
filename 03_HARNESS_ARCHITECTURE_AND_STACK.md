# NEC AI Workbench: Local Architecture, RAG Pipeline, and `start.bat` Stack

**Design Target:** Zero-Docker, single-click `start.bat` local AI workbench for 1 to 4 hour NEC & E-Cell SIT strategy sprints  
**Verified Hardware Envelope:** 12 to 16 GB RAM, NVIDIA RTX 2050/3050 (4 to 6 GB VRAM), Intel Core i5/i7 14th Gen or AMD Ryzen 7  
**Companion Deliverables:** [01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md](file:///d:/NEC%20AI%20WORKBENCH/01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md) | [02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md](file:///d:/NEC%20AI%20WORKBENCH/02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md)

---

## 1. End-to-End System Topology

Every component runs locally inside `d:\NEC AI WORKBENCH\` without Docker, Postgres, Redis, or cloud APIs. System RAM stays protected by keeping embedding and reranking ONNX weights under `220 MB` on CPU while pinning `100%` of LLM layers onto the GPU.

```text
start.bat (Single Entrypoint on D:\)
  |
  |-- [1] Isolates ALL caches & Python runtime inside %~dp0.cache\ (protects C:\)
  |-- [2] Probes free VRAM via nvidia-smi & detects free system RAM
  |-- [3] Launches llama-server (ggml-org/llama.cpp) on 127.0.0.1:8081:
  |       |-- >= 4.8 GiB free -> Qwen3.5-4B Q4_K_M (2.55 GiB) + mmproj-F16 (0.63 GiB)
  |       |-- 3.3 - 4.7 GiB   -> Qwen3.5-4B IQ4_XS (2.31 GiB) + mmproj-F16 (0.63 GiB)
  |       |-- < 3.3 GiB       -> Qwen3.5-2B Q8_0 (2.49 GiB, zero-spill safe mode)
  |-- [4] Runs dummy CUDA/PTX warm-up prompt (clears first-token JIT delay)
  |-- [5] Starts FastAPI + Uvicorn backend on 127.0.0.1:8000
  |       |
  |       |-- INGESTION ENGINE (Offline / Drop-folder)
  |       |     |-- Markdown / CSV / TXT -> Header-aware semantic chunker
  |       |     |-- PPTX / DOCX / XLSX   -> Docling + MarkItDown fallback
  |       |     |-- PDF (incl. Canva)    -> PyMuPDF text check; pages <80 chars
  |       |                                 or >60% image -> GLM-OCR / VLM pass
  |       |
  |       |-- HYBRID RAG ENGINE (CPU ONNX, ~210 MB total RAM)
  |       |     |-- FastEmbed 0.9.1: nomic-embed-text-v1.5-Q (0.130 GiB, 8K ctx)
  |       |     |-- LanceDB 0.42.1: Arrow ANN vector + Tantivy BM25 index
  |       |     |-- Reranker: Xenova/ms-marco-MiniLM-L-6-v2 (0.080 GiB, <50 ms)
  |       |
  |       |-- DUAL-MODE ORCHESTRATOR & SKILLS LAYER
  |       |     |-- Sprint Mode (think=false, fast RAG + image QA)
  |       |     |-- Deep Case Mode (separate session context, think=true, capped)
  |       |     |-- Fallback content extractor: message.content || message.thinking
  |       |     |-- Anti-Slop & Fact Validator (Node v26, <15 ms):
  |       |           metrics.js (score <= 20) + humanize-check.mjs + Indian facts.js
  |       |
  |       |-- EXECUTIVE DOCX BUILDER (Node v26.14.0 + matplotlib)
  |             |-- Chart Generator: Python matplotlib -> 300 DPI PNG exhibits
  |             |-- Document Engine: dolanmiu/docx (Anthropic OOXML DXA rules)
  |             |-- ZIP & XML Gate: pure Python XML check + strip '*/' entries
  |
  |-- [6] Opens offline-first Web Workbench UI at http://127.0.0.1:8000
```

---

## 2. Partition Protection & Single-Click `start.bat` Specification

Audited Windows hosts often have cramped `C:` boot partitions (`6.79 GiB` free observed locally) beside roomy `D:` drives (`49.75 GiB` free). Default installers write gigabytes of models and wheels into `%USERPROFILE%` and `%LOCALAPPDATA%` on `C:`.

### 2.1 Mandatory Environment Variables Set Inside `start.bat`

Export these inside `%~dp0` before calling `uv`, `python`, `llama-server`, or `ollama`:

```bat
@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

REM --- 1. Strict D: / Workbench Directory Cache Isolation ---
set "WB_ROOT=%~dp0"
set "CACHE_ROOT=%WB_ROOT%.cache"
if not exist "%CACHE_ROOT%\uv"        mkdir "%CACHE_ROOT%\uv"
if not exist "%CACHE_ROOT%\python"    mkdir "%CACHE_ROOT%\python"
if not exist "%CACHE_ROOT%\hf"        mkdir "%CACHE_ROOT%\hf"
if not exist "%CACHE_ROOT%\fastembed" mkdir "%CACHE_ROOT%\fastembed"
if not exist "%CACHE_ROOT%\ollama"    mkdir "%CACHE_ROOT%\ollama"
if not exist "%CACHE_ROOT%\tmp"       mkdir "%CACHE_ROOT%\tmp"
if not exist "%WB_ROOT%exports"       mkdir "%WB_ROOT%exports"

set "UV_CACHE_DIR=%CACHE_ROOT%\uv"
set "UV_PYTHON_INSTALL_DIR=%CACHE_ROOT%\python"
set "HF_HOME=%CACHE_ROOT%\hf"
set "FASTEMBED_CACHE_PATH=%CACHE_ROOT%\fastembed"
set "OLLAMA_MODELS=%CACHE_ROOT%\ollama"
set "TEMP=%CACHE_ROOT%\tmp"
set "TMP=%CACHE_ROOT%\tmp"

REM --- 2. Probe Free VRAM via nvidia-smi (in MiB) ---
set "FREE_VRAM=0"
for /f "usebackq tokens=*" %%A in (`nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2^>nul`) do (
    set "FREE_VRAM=%%A"
    goto :got_vram
)
:got_vram
echo [Workbench] Detected Free VRAM: %FREE_VRAM% MiB

REM --- 3. Select Exact Tier Without CPU Spillover ---
set "MODEL_FILE=%WB_ROOT%models\Qwen3.5-4B-IQ4_XS.gguf"
set "MMPROJ_FILE=%WB_ROOT%models\mmproj-Qwen3.5-4B-F16.gguf"
set "CTX_SIZE=6144"

if %FREE_VRAM% GEQ 4900 (
    set "MODEL_FILE=%WB_ROOT%models\Qwen3.5-4B-Q4_K_M.gguf"
    set "CTX_SIZE=12288"
    echo [Workbench] Tier A (6 GB VRAM): Qwen3.5-4B Q4_K_M + Vision + 12K ctx
) else if %FREE_VRAM% GEQ 3350 (
    set "MODEL_FILE=%WB_ROOT%models\Qwen3.5-4B-IQ4_XS.gguf"
    set "CTX_SIZE=6144"
    echo [Workbench] Tier B (4 GB VRAM): Qwen3.5-4B IQ4_XS + Vision + 6K ctx
) else (
    set "MODEL_FILE=%WB_ROOT%models\Qwen3.5-2B-Q8_0.gguf"
    set "MMPROJ_FILE=%WB_ROOT%models\mmproj-Qwen3.5-2B-F16.gguf"
    set "CTX_SIZE=6144"
    echo [Workbench] Tier C (Low Free VRAM): Qwen3.5-2B Q8_0 + Vision Fallback
)

REM --- 4. Bootstrap Python 3.12 + Virtualenv inside D: via uv ---
where uv >nul 2>&1
if errorlevel 1 (
    echo [Workbench] Installing uv into %WB_ROOT%bin ...
    powershell -ExecutionPolicy Bypass -Command "$env:UV_INSTALL_DIR='%WB_ROOT%bin'; irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%WB_ROOT%bin;%PATH%"
)
if not exist "%WB_ROOT%.venv\Scripts\python.exe" (
    uv python install 3.12
    uv venv "%WB_ROOT%.venv" --python 3.12
    uv pip install --python "%WB_ROOT%.venv\Scripts\python.exe" -r "%WB_ROOT%requirements.txt"
)

REM --- 5. Launch llama-server + Warm Up CUDA Kernels ---
start "NEC-LLM-Server" /B "%WB_ROOT%bin\llama-server.exe" ^
    -m "%MODEL_FILE%" --mmproj "%MMPROJ_FILE%" ^
    -ngl 999 -c %CTX_SIZE% -ctk q8_0 -ctv q8_0 ^
    --flash-attn on --host 127.0.0.1 --port 8081

echo [Workbench] Waiting for llama-server health on 127.0.0.1:8081 ...
:wait_llm
powershell -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8081/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    timeout /t 1 /nobreak >nul
    goto :wait_llm
)

REM Clear first-token CUDA JIT compilation stall before opening browser
powershell -Command "Invoke-RestMethod -Uri 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body '{\"messages\":[{\"role\":\"user\",\"content\":\"ping\"}],\"max_tokens\":1}' | Out-Null"

REM --- 6. Start FastAPI UI & Open Browser ---
start "" http://127.0.0.1:8000
"%WB_ROOT%.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000
```

*Operational Guardrail:* If the user closes `start.bat` or kills the console, add a startup PID cleanup (`taskkill /F /IM llama-server.exe`) at the top of `start.bat` so orphaned servers never hold `3.1 GiB` of ghost VRAM across restarts.

---

## 3. Fast Hybrid RAG & Visual Ingestion Architecture

### 3.1 Ingestion Pipeline (Handling Clean Docs, PPTX Decks & Canva PDFs)

| Source Type | Extraction Tool | Chunk Strategy & Metadata | Why This Works |
| :--- | :--- | :--- | :--- |
| **Markdown Case Bible** (`02_CASE_STUDIES...md`) | Native Python Markdown H2/H3 splitter | `350 to 550` tokens per chunk; `60` token overlap; prepend `[Company \| Sector \| Fiscal Year]` header to every sub-chunk | Every chunk retrieved by vector or BM25 keeps full company and fiscal year attribution, blocking entity mix-ups. |
| **Office Decks & Sheets** (`.pptx`, `.docx`, `.xlsx`) | `docling 2.158.0` primary; `markitdown 0.1.10` for `.xlsx`/`.csv`/`.html` | Preserve speaker notes, slide titles, and Markdown tables verbatim | Captures pitch financial slides (`BOM ₹53,000`, `Ask ₹35L`) cleanly without dropping table columns. |
| **Standard & Canva PDFs** (`Annual Report.pdf`) | `pymupdf` (`PyMuPDF4LLM`) + visual threshold trigger | Check extracted character count + image area per page. If `chars < 80` or `image_coverage > 0.60`, rasterize page at `180 DPI` PNG | Prevents missing poster text (like `Annual Report.pdf` Page 26 `TEAMS` and Page 39 `Think Fusion` poster) while avoiding slow OCR on normal text pages. |
| **Bulk Raster Scan Mode** | Isolated `GLM-OCR` (`0.9B`, `1.8 GB` `q8_0`) | Run offline before opening chat server (`unload` after ingest), writing Markdown `.md` files into `data/ocr_cache/` | Keeps live Q&A VRAM untouched while extracting `94.62` OmniDocBench accuracy on scanned exhibits. |

### 3.2 Hybrid Search & Rerank Pipeline (`<150 ms` Total Retrieval Budget)

1. **Dual Query Preparation:** For every user query, compute both an INT8 dense vector via `nomic-ai/nomic-embed-text-v1.5-Q` (`0.130 GiB` RAM, prefix `"search_query: "`) and an exact BM25 token query via `Qdrant/bm25` / LanceDB Tantivy FTS.
2. **Parallel Hybrid Recall:** Fetch `top 25` vector candidates + `top 25` BM25 candidates from embedded `LanceDB` (`data/lancedb/`), optionally filtered by metadata (`sector`, `source_type = "ecell"`, `year >= 2025`).
3. **Reciprocal Rank Fusion (RRF) + Cross-Encoder Rerank:** Merge deduplicated candidates (`<= 40` chunks) and score with `Xenova/ms-marco-MiniLM-L-6-v2` (`0.080 GiB` CPU ONNX, `<50 ms`).
4. **Strict Context Packing (`2,500 to 3,500` tokens max):** Inject only the top `6 to 8` reranked chunks wrapped in XML source envelopes:
   ```xml
   <source id="ECELL_THINK_FUSION_2024" origin="Annual Report.pdf p.37-38" date="2024-11-23">
   Think Fusion 2024 drew 350 attendees to SIT Auditorium on November 23, 2024. Keynote: Nehal Mehta (President, Rainbow Secure). Budget: ₹20,500 total (Snacks ₹6,500, Cash Prize ₹5,000, Decor ₹5,000, Print ₹2,000, Misc ₹2,000).
   </source>
   ```
   Keeping RAG injection under `3,500` tokens leaves plenty of headroom inside a `6K` to `12K` context window on 4 GB cards.

### 3.3 Live Image & Chart Understanding Flow

When the user pastes or drags a screenshot, handwritten whiteboard photo, or financial chart into the workbench:
1. Resize longest dimension to `<= 1280 px` in Python `Pillow` (`JPEG q=90` or `PNG`), cutting vision token count without blurring small table digits.
2. Route image + prompt to `Qwen3.5-4B` (`llama-server` multimodal slot) with `thinking` **disabled** (`chat_template_kwargs: {"enable_thinking": false}` or empty reasoning budget) during initial visual extraction so every read digit outputs directly to `message.content` at `25+ tok/s`.
3. Extract a structured JSON/Markdown table of visible image facts first (`[IMAGE: extracted table]`), then feed that extracted evidence into the reasoning or DOCX step alongside retrieved RAG chunks.

---

## 4. Production System Prompts & Anti-Slop Skill Architecture

Place these system prompt layers inside `app/prompts/` and assemble them per route (`sprint`, `deep_case`, `docx_export`, `judge_qa`).

### 4.1 Layer 1: Precision Grounding & Zero-Hallucination Kernel (Always On)

```text
ROLE: You are the NEC Strategy & Case Analyst for E-Cell SIT (Saffrony Institute of Technology).

GROUNDING & ACCURACY PROTOCOL:
1. Treat the retrieved <source> blocks and any attached image exhibits as your primary factual authority.
2. Every financial figure, percentage, date, team name, rank, or budget item must trace directly to a retrieved <source> tag, an uploaded image, or explicit user input.
3. Tag unverified competition projections explicitly as [ASSUMPTION] and state the underlying logic.
4. NEVER blend fiscal years or accounting definitions silently (e.g., Blinkit FY26 inventory-ownership GAAP revenue vs. Instamart marketplace take-rate revenue). Always state the fiscal year and basis.
5. If a requested number, date, or entity is absent from the retrieved context and attached images, reply explicitly:
   "Not present in verified knowledge base: [missing fact]. Provide the exhibit or confirm whether to model an [ASSUMPTION]."
   Do NOT invent citations, round numbers up, or pad gaps with guesses.
```

### 4.2 Layer 2: Humanizer Anti-AI-Slop Rules (Always On)

Distilled directly from `blader/humanizer` (`v4.0.0`), `Aboudjem/humanizer-skill` (`always-on-templates.md`), and `haidrrrry/humanize-ai-writing`:

```text
WRITING & PROSE RULES (STRICT):
1. Voice: Write like a sharp strategy consultant speaking to founders and judges. Direct, plain, concrete.
2. Sentence Rhythm: Mix short punchy sentences (4 to 8 words) with deeper analytical sentences (18 to 30 words). Never write three consecutive sentences of similar length.
3. Punctuation Ban: ZERO em dashes (—) and ZERO spaced en dashes (–). Use commas, colons, parentheses, or periods. Use straight quotes (" ').
4. Vocabulary Ban: Never use delve, tapestry, testament, underscore, pivotal, intricate, meticulous, garner, vibrant, bolster, enduring, interplay, crucial, valuable, exemplify, renowned, groundbreaking, boast, nestled, realm, embark, leverage, elevate, unlock, unleash, robust, seamless, holistic, myriad, plethora, cornerstone, beacon, paradigm, synergy, showcasing, fostering, additionally, moreover, furthermore, notably, cutting-edge, world-class, state-of-the-art, game-changer, revolutionary.
5. Structure Bans:
   - No "not X, but Y" or "not just X, but Y" theatrical contrasts. State the point directly.
   - No forced rule-of-three lists unless three genuinely distinct items exist.
   - No copula avoidance ("serves as", "stands as", "functions as"); use "is", "are", and "has".
   - No dangling "-ing" filler ("highlighting that...", "underscoring its...", "ensuring...").
   - No staged openers ("Let's dive in", "Here's what you need to know", "Great question!"). Start immediately with the answer.
   - No hollow wrap-up paragraphs ("In summary,", "Overall,", "Ultimately,", "The future looks bright"). End on the last concrete fact or recommendation.
6. Active Actors: Name who did what ("Ather sold 262,942 units in FY26" instead of "strong growth was achieved").
```

### 4.3 Layer 3: Dual-Mode Inference Router & Ollama Fallback Guard

- **Sprint Mode (`think = false`):** Used for rapid RAG fact checks, live judge Q&A rebuttals, and image extraction (`<3 seconds` latency). Uses dedicated session slot `slot_id=0` so KV cache prefixes stay hot.
- **Deep Case Mode (`think = true`, `max_reasoning_tokens = 1024`):** Used for financial modeling, unseen MECE decomposition, and full DOCX report planning. Uses dedicated session slot `slot_id=1` so toggling thinking never triggers KV-cache invalidation (`Ollama #20253`).
- **Defensive Response Parser:** Always read `reply = message.get("content") or message.get("thinking") or ""` when using Ollama or hybrid servers (`Ollama #14716` & `#18916` safeguard), stripping internal scratchpad tags before displaying or passing text downstream.

### 4.4 Layer 4: Deterministic Post-Generation Quality & Fact Gate (`<15 ms`)

Before rendering final answers or exporting `.docx`, run a tiny local Node v26 script (`validators/audit_output.mjs`) adapted from `Aboudjem/humanizer-skill` + `haidrrrry/humanize-ai-writing`:
1. **`metrics.js` (`scoreText`):** Target score `<= 20` (`Pristine`). Auto-flags low sentence-length variance (`CoV < 0.45`), repeated trigrams, or lexical tells.
2. **`humanize-check.mjs` (competition-tuned):** Blocks banned AI words, em dashes, fake significance, and chatbot wrappers while allowing literal comparison phrasing inside structured data tables.
3. **Extended `facts.js` (`diffFacts` with Indian Grouping):** Adds regex `\b\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?\b` plus `₹` / `Cr` / `Lakh` / `%` checks whenever an optional polish pass rewrites prose, guaranteeing **zero dropped or altered numbers** between raw RAG synthesis and final human copy.

---

## 5. Fast, Immersive Executive `.docx` Generation Pipeline

Using local `Node v26.14.0` + `dolanmiu/docx` (`npm install docx` into `%~dp0docx_engine` on `D:`) produces bespoke Word reports in under `2 seconds` without waiting on Python COM automation or LibreOffice.

### 5.1 Embedded Chart + OOXML Layout Flow

1. **Charts First (`app/charts.py`):** If the response includes financial projections, Bear/Base/Bull sensitivity, or peer comparisons (e.g., Blinkit vs Zepto vs Instamart), `matplotlib` renders clean `300 DPI` PNG charts (`figsize=(6.4, 3.4)`, clean spine removal, direct data labels, muted corporate navy/teal/amber palette) to `.cache/tmp/chart_*.png`.
2. **DOCX Assembly (`docx_engine/build_doc.mjs`):** Reads structured JSON (`title`, `subtitle`, `metadata`, `executive_summary`, `sections`, `tables`, `chart_paths`, `citations`) and enforces every rule from `anthropics/skills/skills/docx/SKILL.md`:
   - Explicit page size (`Width: 12240, Height: 15840` DXA for US Letter, or `11906 x 16838` DXA for A4) with `0.75 in` (`1080 DXA`) clean executive margins.
   - Every table specifies **both** `columnWidths: [...]` in DXA **and** per-cell `width: { size: ..., type: WidthType.DXA }` summing strictly to printable width (`10080 DXA` on Letter).
   - Header rows use `ShadingType.CLEAR` with `fill: "1B365D"` (deep slate navy) and white bold text; zebra rows use `"F4F6F9"` (`ShadingType.CLEAR`, never `SOLID`).
   - Bullet lists use a `numbering` config with `LevelFormat.BULLET` (never hardcoded `•` characters).
   - Headings (`heading1`, `heading2`, `heading3`) declare explicit font (`Segoe UI` / `Calibri`), size (`32`, `26`, `22` half-points), spacing (`before`, `after`), and `keepNext: true` so headings never strand at page bottoms.
   - Zero `\n` strings inside `TextRun`; every paragraph breaks cleanly as its own `Paragraph` object. `PageBreak` is always wrapped inside a `Paragraph`.
   - Running header + footer with page numbers (`Page X of Y`) and right-aligned `PositionalTab` metadata.
3. **Pure Python OOXML Sanity Validator (`validators/validate_docx.py`):**
   - Strips directory entries (`*/`) from the `.docx` ZIP archive so Microsoft Word and Google Docs cloud co-editing never reject the archive.
   - Parses `word/document.xml`, `word/styles.xml`, `[Content_Types].xml`, and `_rels/.rels` with Python `xml.etree.ElementTree` to catch malformed XML, missing `type:` on `ImageRun`, or broken relationships in `<20 ms` (without requiring `soffice` or `pdftoppm`).

---

## 6. Interactive Local Workbench UI Design (Anti-AI-Slop, Offline-First)

Serve a clean, distraction-free web workspace from FastAPI (`app/static/index.html` + vanilla JS/CSS, zero external CDNs so it works 100% offline inside competition halls):

- **Left Rail (Context & Hardware Telemetry):**
  - Live `VRAM` / `RAM` pill (`e.g., 3.18 / 4.00 GiB VRAM | 28.4 tok/s`).
  - Domain Filter Chips: `All Knowledge`, `E-Cell SIT`, `Indian Cases`, `Global Cases`, `My Exhibits`.
  - One-Click Competition Playbooks: `15-Min Unseen Case Sprint`, `Eureka! Pitch Stress-Test`, `Judge Q&A Simulator`, `Financial Unit-Economics Check`.
  - Drag-and-drop ingestion dropzone for late PDFs/LinkedIn exports/images (`auto-indexes into LanceDB`).
- **Center Workspace (Evidence-Grounded Chat & Image Canvas):**
  - Paste or drop screenshots/charts directly into the prompt bar (`Ctrl+V` clipboard image support).
  - Mode Switcher: `Sprint (Fast, Think Off)` vs `Deep Case (Reasoning On)`.
  - Streaming answer canvas with **clickable `[SOURCE]` badges** opening a side peek of the exact raw chunk text and origin file.
  - Inline quality bar under every response showing: `Humanizer Score: 14/100 (Pristine) | Facts Verified: 100% | Latency: 2.1s`.
- **Right Drawer (DOCX Studio):**
  - Template selector (`Executive 1-Page Brief`, `Full Case Study Memo`, `Pitch Defense & Unit Economics Pack`).
  - Editable section outline + `Generate & Download .docx` button outputting cleanly into `exports\`.

---

## 7. Target Repository Structure (`d:\NEC AI WORKBENCH\`)

Use this exact layout when scaffolding the codebase in the implementation phase:

```text
d:\NEC AI WORKBENCH\
|-- 01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md
|-- 02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md
|-- 03_HARNESS_ARCHITECTURE_AND_STACK.md
|-- start.bat                        # Single-click bootstrap, cache isolation, VRAM tiering, warm-up
|-- requirements.txt                 # FastAPI, Uvicorn, LanceDB, FastEmbed, Docling, MarkItDown, PyMuPDF, Matplotlib
|-- .cache\                          # ALL uv, Python 3.12, HF, FastEmbed, Ollama, and temp files (protects C:\)
|-- bin\                             # Local uv.exe + llama-server.exe (CUDA build)
|-- models\                          # Qwen3.5-4B (IQ4_XS / Q4_K_M), Qwen3.5-2B, mmproj-F16, optional GLM-OCR
|-- data\
|   |-- ecell\                       # Drop LinkedIn Print-to-PDF exports, E-Cell docs, pitch decks here
|   |-- cases\                       # Pre-loaded 02_CASE_STUDIES...md + extra PDFs/CSVs
|   |-- ocr_cache\                   # GLM-OCR / VLM extracted markdown from Canva PDFs & images
|   |-- lancedb\                     # Embedded Arrow vector + Tantivy BM25 index
|-- app\
|   |-- main.py                      # FastAPI server, SSE streaming, UI static mount, upload endpoint
|   |-- config.py                    # VRAM tiers, context caps, cache paths
|   |-- ingest.py                    # Markdown/Docling/MarkItDown/PyMuPDF + Canva visual fallback
|   |-- rag.py                       # FastEmbed + LanceDB hybrid search + MiniLM rerank + XML packer
|   |-- llm.py                       # llama-server / Ollama client + content||thinking fallback
|   |-- charts.py                    # High-DPI matplotlib exhibit generator
|   |-- prompts\
|   |   |-- kernel.txt               # Grounding & zero-hallucination rules
|   |   |-- humanizer.txt            # Anti-AI-slop rules & vocabulary bans
|   |   |-- playbooks.py             # Unseen case sprint, Eureka pitch, judge Q&A prompts
|   |-- static\                      # Offline HTML/CSS/JS workbench UI (clipboard image paste, source drawer)
|-- docx_engine\
|   |-- package.json                 # Local Node v26 dependency: "docx"
|   |-- build_doc.mjs                # Anthropic OOXML DXA-strict builder with chart embedding
|-- validators\
|   |-- audit_output.mjs             # metrics.js + humanize-check.mjs + Indian facts.js gate
|   |-- validate_docx.py             # Pure-Python XML/relationship validator & ZIP dir stripper
|-- exports\                         # Final competition .docx deliverables
```

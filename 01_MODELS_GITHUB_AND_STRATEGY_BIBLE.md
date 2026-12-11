# NEC AI Workbench: Verified Models, GitHub Ecosystem, and Competition Strategy

**Audit Date:** December 11, 2026  
**Target Competition:** National Entrepreneurship Challenge (NEC) & E-Cell SIT Strategy Rounds (1 to 4 hour sprint format)  
**Target Hardware Envelope:** 16 GB RAM, NVIDIA RTX 2050 or RTX 3050 (4 to 6 GB VRAM), Intel Core i5/i7 14th Gen or AMD Ryzen 7  
**Companion Deliverables:** [02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md](file:///d:/NEC%20AI%20WORKBENCH/02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md) | [03_HARNESS_ARCHITECTURE_AND_STACK.md](file:///d:/NEC%20AI%20WORKBENCH/03_HARNESS_ARCHITECTURE_AND_STACK.md)

---

## 1. Hardware Reality Check and Runtime Constraints

Before selecting a single model or repository, the target laptop envelope must be reconciled against the actual machine verified in this workspace. Competition laptops frequently carry less memory headroom than spec sheets imply once a browser, PDF viewer, and local UI are running.

| Resource | Competition Spec Target | Verified Local Host (Lenovo 83GS) | Engineering Consequence |
| :--- | :--- | :--- | :--- |
| **GPU & VRAM** | RTX 2050 / 3050 (4 to 6 GB) | NVIDIA RTX 2050, 4096 MiB (`164 MiB` idle used; `~3.5 to 3.7 GiB` free under desktop load) | Primary VLM + KV cache must fit strictly under `3.4 GiB` on 4 GB cards (`-ngl 999`) to avoid PCIe spill. |
| **System RAM** | 16 GB DDR4 / DDR5 | 12 GB single-channel DDR5-4800 (`11.71 GiB` usable; `2.73 GiB` free during active desktop session) | CPU-offloaded LLMs and multi-gigabyte ONNX embeddings (`>0.5 GB`) stall or swap. Keep CPU RAG models `<250 MB`. |
| **CPU** | Intel i5/i7 14th Gen or Ryzen 7 | Intel Core i5-12450HX (8 cores / 12 threads) | Fast enough for INT8 ONNX embedding (`~10 to 25 ms/chunk`) and MiniLM reranking (`<50 ms` per 50 docs). |
| **Disk Partitions** | Single or dual SSD | `C:` `6.79 GiB` free; `D:` `49.75 GiB` free | Default `Ollama`, `uv`, HuggingFace, and `FastEmbed` caches write to `C:` and will crash installs at 0 bytes. Redirect all caches to `D:` (`%~dp0.cache`). |
| **Pre-installed Toolchain** | Windows 11 local terminal | `node v26.14.0`, `git 2.55.0.windows.3`, `winget.exe`; missing `python` (Store stub only), `ollama`, `llama-server`, `pandoc`, `soffice` | Build DOCX generation natively on `Node v26` (`dolanmiu/docx`); bootstrap Python 3.12 via `uv` inside `D:`. |

Single-channel DDR5-4800 with `~2.7 to 4.0 GiB` of live free RAM makes any hybrid CPU/GPU LLM split painfully slow (`6 to 12 tok/s`). Full GPU residency (`-ngl 999`) with quantized weights and compressed KV cache is non-negotiable for live competition Q&A.

---

## 2. Benchmark-Verified Local AI Models

Every model below was verified directly against official HuggingFace model cards, Ollama registry manifests, Unsloth GGUF file sizes, and `llama.cpp` / `Ollama` issue trackers on December 11, 2026.

### 2.1 Primary Vision-Language and Reasoning Models (4 to 6 GB VRAM Class)

The prompt requires a fast local brain that also reads charts, financial screenshots, pitch deck slides, and handwritten or photographed case exhibits without needing a slow external OCR pipeline on every turn.

| Model | Params (Total / Active) | License | MMLU-Pro | GPQA-D | IFEval | MMMU | DocVQA | OCRBench | OmniDocBench v1.5 *(Scale)* |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **Qwen3.5-4B** *(Primary)* | ~4B (75% linear DeltaNet) | Apache-2.0 | **79.1** | **76.2** | **89.8** | **77.6** | *(MMLongDoc 54.2)* | **85.0** | **86.2** *(0-100, higher better)* |
| **Qwen3.5-2B** *(4 GB Safe Fallback)* | ~2B hybrid VLM | Apache-2.0 | 66.5 *(55.3 NT)* | 51.6 | 78.6 *(61.2 NT)* | 64.2 | *(MMLongDoc 45.4)* | 84.5 / 85.4 | 79.8 / 80.9 *(0-100, higher better)* |
| **Qwen3-VL-4B-Instruct** *(Pure Vision Alt)* | 4.4B (36 full-attn) | Apache-2.0 | 67.1 | - | 82.3 | 67.4 | **95.3** | 80.8 *(881 v1)* | 80.0 *(0-100, higher better)* |
| **InternVL3.5-4B** | 4.7B (0.3B ViT + Qwen3-4B) | Apache-2.0 | - | - | - | 66.6 | 92.4 | 815 (81.5%) | - |
| **MiniCPM-V 4.0** | 4.1B (SigLIP2 + MiniCPM4-3B) | Apache-2.0 | - | - | - | 51.2 | 92.9 | 894 *(862 unified)* | - |
| **Qwen2.5-VL-3B-Instruct** | 3.8B | Qwen | - | - | - | 53.1 | 93.9 | 82.2 to 82.8 | - |
| **Phi-4-multimodal-instruct** | 5.6B (Text + Vision + Audio) | MIT | - | - | - | 55.1 | 93.2 | 84.4 | - |
| **Gemma 4 E4B** | 8B / 4.5B eff. (PLE) | Apache-2.0 | 69.4 | 58.6 | - | *(MMMU-Pro 52.6)* | - | - | `0.181` *(Edit Dist., lower better)* |
| **Gemma 4 E2B** | 5.1B / 2.3B eff. (PLE) | Apache-2.0 | 60.0 | 43.4 | - | *(MMMU-Pro 44.2)* | - | - | `0.290` *(Edit Dist., lower better)* |
| **Gemma 3 4B** | 4B VLM | Gemma | 43.6 IT *(29.2 PT)* | 30.8 IT *(15.0 PT)* | - | 48.8 IT *(39.2 PT)* | 75.8 IT *(72.8 PT)* | *(TextVQA 58.9 PT)* | - |
| **GLM-OCR** *(Ingestion Only)* | 0.9B | MIT | N/A | N/A | N/A | N/A | N/A | **94.0** | **94.62** *(0-100, higher better)* |
| **PaddleOCR-VL-1.5 / 1.6** *(Ingestion Alt)* | 0.9B | Apache-2.0 | N/A | N/A | N/A | N/A | N/A | 75.3 *(v1.5)* | 94.5 *(1.5)* / **96.33** *(v1.6)* |

*(NT = Non-Thinking mode. Verified source caveats: Gemma 4 reports OmniDocBench v1.5 using Normalized Edit Distance where lower is better (`0.181` E4B, `0.290` E2B), while Qwen3.5, GLM-OCR, and PaddleOCR report 0 to 100 accuracy where higher is better. Similarly, `Qwen3-VL-4B-Instruct` scored `881` on original OCRBench v1 and `80.8` under Qwen3.5's unified eval suite. Do not mix scales when comparing.)*

### 2.2 Exact Footprint and VRAM Fit Matrix (Unsloth GGUF vs Ollama Registry)

Ollama's registry bundles often ship with larger default quantization + multimodal projectors (`mmproj`) than direct Unsloth GGUF builds, a difference that decides whether an RTX 2050 4 GB stays in VRAM or drops to `8 tok/s` CPU spill.

| Model | Unsloth `IQ4_XS` + `mmproj-F16` | Unsloth `Q4_K_M` + `mmproj-F16` | Ollama Registry Default Pull | 4 GB RTX 2050 Fit | 6 GB RTX 3050 Fit |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`Qwen3.5-4B`** *(Recommended)* | **2.94 GiB** (`2.31` + `0.63`) | **3.18 GiB** (`2.55` + `0.63`) | `3.096 GB` (`qwen3.5:4b`) | **Fits via `llama-server`** (`IQ4_XS` + `mmproj`, or `Q4_K_M` text-only `2.55 GiB` + lazy vision) | **Sweet Spot** (`Q4_K_M` + `mmproj`, 8K to 16K ctx, `25 to 45 tok/s`) |
| **`Qwen3.5-2B`** *(Sprint Fallback)* | `1.71 GiB` (`1.09` + `0.62`) | **1.81 GiB** (`1.19` + `0.62`) | `2.499 GB` (`qwen3.5:2b`) | **Zero-spill guaranteed** (`Q8_0` fits at `2.49 GiB`) | Instant sub-second TTFT sprint backup |
| **`Qwen3-VL-4B-Instruct`** | `2.89 GiB` (`2.11` + `0.78`) | `3.11 GiB` (`2.33` + `0.78`) | `3.107 GB` (`qwen3-vl:4b`) | Tight (`4K` ctx max; high KV growth) | Fits cleanly (`8K` ctx) |
| **`Gemma 4 E2B`** | `3.70 GiB` (`2.78` + `0.92`) | `3.81 GiB` (`2.89` + `0.92`) | `4.272 GB` (`gemma4:e2b`) | **Spills to RAM** (exceeds 3.5 GiB free) | Fits (`4K to 8K` ctx), trails Qwen3.5-4B by 19 pts on MMLU-Pro |
| **`Gemma 4 E4B`** | `5.31 GiB` (`4.39` + `0.92`) | `5.56 GiB` (`4.64` + `0.92`) | `6.132 GB` (`gemma4:e4b`) | **No** | **Spills to RAM** (Ollama `6.132 GB` exceeds 6 GB card) |
| **`GLM-OCR` (`0.9B`)** | ~`1.0 GB` (HF Q4) | ~`1.2 to 1.6 GB` | `2.473 GB` (`glm-ocr:latest`) | Runs isolated during PDF ingestion (`1.8 GB` `q8_0`) | Runs effortlessly for bulk document OCR |

### 2.3 Why `Qwen3.5-4B` Beats Every Other 4B-Class Alternative

1. **4.5x Lower KV-Cache Growth (`config.json` Verified):** `Qwen/Qwen3.5-4B` uses `full_attention_interval: 4`. Out of 32 total layers, 24 are linear Gated DeltaNet recurrent layers with fixed state memory, leaving only 8 full-attention layers with 4 KV heads. Compare that to `Qwen3-VL-4B-Instruct` (`36` full-attention layers x `8` KV heads). Under 6K to 8K RAG context windows on a 4 GB card, `Qwen3.5-4B` prevents out-of-memory crashes that hit pure-attention models.
2. **Reasoning vs Non-Thinking Speed Control:** In Thinking mode, `Qwen3.5-4B` reaches `79.1` on MMLU-Pro and `76.2` on GPQA Diamond, matching models five times its size. When fast RAG lookup matters more than multi-step math, disabling thinking (`enable_thinking=false` / reasoning budget `0`) cuts output latency by 2x to 3x, though MMLU-Pro drops from `79.1` to `~74.8` and IFEval drops from `89.8` to `~85.7`. Never run `Qwen3.5-2B` in Non-Thinking mode for complex synthesis because its MMLU-Pro falls 11.2 points (`66.5` to `55.3`) and IFEval drops 17.4 points (`78.6` to `61.2`).
3. **Strong Built-In Chart and Document Vision:** With `86.2` on OmniDocBench1.5, `85.0` on OCRBench, `89.6` on AI2D, `70.8` on CharXiv (research charts), and `77.6` on MMMU, a single `Qwen3.5-4B` instance handles normal text RAG, pitch-deck screenshot analysis, financial table reading, and chart interpretation without loading a second vision server during Q&A.
4. **Why Direct `llama-server` (`llama.cpp`) Beats `Ollama` Here:** Verified `ollama/ollama` GitHub issues show real operational traps for `qwen3.5:4b`:
   - **Issue `#14716`:** Image inputs sent to `qwen3.5` in Ollama can dump the actual answer into `message.thinking` and return an empty `message.content`.
   - **Issues `#18916` & `#17777`:** Long thinking turns can halt early (`done_reason: "stop"`) with empty `content`.
   - **Issue `#20253`:** Flipping `think: true` and `think: false` inside the same Ollama session invalidates the KV cache and forces full prompt re-prefill.
   - **Issue `#14579`:** Community benchmarks document slower `Qwen3.5` token throughput on Ollama than native `llama.cpp`.
   - **Issue `#17347`:** Hybrid Gated DeltaNet models with `q8_0` KV cache require patched runtime builds to avoid premature stops.
   Using `llama-server` directly gives deterministic control over `-ctk q8_0 -ctv q8_0 -ngl 999`, exact `IQ4_XS` weights (`2.31 GiB`), conditional `--mmproj` loading on 4 GB cards, and OpenAI-compatible SSE streaming. Keep `Ollama` strictly as an optional user-selected fallback backend.

### 2.4 CPU Embeddings and Cross-Encoder Rerankers (`fastembed 0.9.1` Verified)

Inspecting `qdrant/fastembed` Python source files (`text/onnx_embedding.py`, `pooled_embedding.py`, `last_token_normalized_embedding.py`, `sparse/bm25.py`, `rerank/cross_encoder/onnx_text_cross_encoder.py`) revealed a critical compatibility trap: `Snowflake/snowflake-arctic-embed-m-v2.0` and `nomic-embed-text-v2-moe` exist in Rust `fastembed-rs`, **not** in Python `fastembed` (`ValueError` at runtime).

| Component | Model ID (Python `fastembed 0.9.1`) | ONNX Footprint (CPU RAM) | Context / Metric | Hardware Verdict |
| :--- | :--- | :---: | :--- | :--- |
| **Primary Dense Embedder** | **`nomic-ai/nomic-embed-text-v1.5-Q`** | **0.130 GiB (130 MB)** | 8,192 tokens, MTEB ~62.3 | **Adopt.** Leaves `>2.5 GiB` RAM safe headroom; handles full case briefs without chunk truncation. |
| **Alternative Dense Embedder** | `BAAI/bge-base-en-v1.5` | 0.210 GiB (210 MB) | 512 tokens, MTEB ~63.6 | Strong accuracy on short chunks (`<=384` tokens), safe on 12 to 16 GB RAM. |
| **Sparse Lexical Matcher** | **`Qdrant/bm25`** | Negligible (`<10 MB`) | Exact keyword / ticker match | **Adopt.** Essential for exact startup names (`Skillbridge`, `EU24061992`, `₹5,905.19 Cr`). |
| **Primary Reranker** | **`Xenova/ms-marco-MiniLM-L-6-v2`** | **0.080 GiB (80 MB)** | `<50 ms` for 50 docs CPU | **Adopt.** Apache-2.0, ultra-low RAM, sharp precision lift on top-40 hybrid candidates. |
| **Heavier Reranker Opt-In** | `BAAI/bge-reranker-v2-m3-int8` | 0.570 GiB (570 MB) | Strong multilingual/table rank | Use only on 16 GB RAM machines with `>6 GB` free RAM. |
| **Rejected on 12-16 GB Spec** | `Qwen/Qwen3-Embedding-0.6B` / `BAAI/bge-reranker-v2-m3` FP32 | `2.38 GiB` / `2.27 GiB` | MTEB 70.70 (English) | **Reject.** Consumes nearly all free RAM on active Windows laptops and triggers paging. |

---

## 3. Audited GitHub Repository Ecosystem (23 Repos Verified)

All star counts, licenses, and Python 3.12 Windows compatibility were verified live on December 11, 2026.

### 3.1 Core Adopted Stack

| Layer | Repository | Stars | License | Role in NEC Workbench & Verification Notes |
| :--- | :--- | ---: | :--- | :--- |
| **Local LLM Engine** | [`ggml-org/llama.cpp`](https://github.com/ggml-org/llama.cpp) | 138,630 | MIT | `llama-server` runs Unsloth `Qwen3.5-4B` `IQ4_XS` (`2.31 GiB`) + `mmproj` (`0.63 GiB`) inside 4 GB VRAM with exact KV quant (`-ctk q8_0`). |
| **Fallback LLM Engine** | [`ollama/ollama`](https://github.com/ollama/ollama) | 189,862 | MIT | Secondary runtime for 6 GB RTX 3050 laptops or running isolated `glm-ocr:q8_0` during document ingestion. |
| **Primary PDF/Deck Parser** | [`docling-project/docling`](https://github.com/docling-project/docling) | 71,808 | MIT | Structured PDF, PPTX, and DOCX ingestion with table reconstruction (`docling 2.158.0` supports Python 3.10 to 3.13). |
| **Fast Text Parser** | [`microsoft/markitdown`](https://github.com/microsoft/markitdown) | 200,788 | MIT | Lightweight fallback (`markitdown 0.1.10`) for XLSX, CSV, HTML, and clean Office documents without heavy ML dependencies. |
| **Fast PDF Fallback** | [`pymupdf/PyMuPDF`](https://github.com/pymupdf/PyMuPDF) | 11,287 | AGPL-3.0 | `PyMuPDF4LLM` (`~278 MB` install, `~120+ pg/min` CPU) plus page rasterization for visual Canva PDFs before VLM OCR. |
| **Hybrid Vector + FTS DB** | [`lancedb/lancedb`](https://github.com/lancedb/lancedb) | 12,071 | Apache-2.0 | Embedded serverless columnar Arrow database (`lancedb 0.42.1`) combining ANN vector search + Tantivy BM25 in one local folder. Zero daemon. |
| **ONNX Embeddings & Rerank** | [`qdrant/fastembed`](https://github.com/qdrant/fastembed) | 3,331 | Apache-2.0 | `fastembed 0.9.1` (`onnxruntime 1.32.0`) runs `nomic-embed-text-v1.5-Q`, `Qdrant/bm25`, and `Xenova/ms-marco-MiniLM-L-6-v2` on CPU in milliseconds. |
| **Primary DOCX Builder** | [`dolanmiu/docx`](https://github.com/dolanmiu/docx) | 6,028 | MIT | Programmatic OOXML generator running natively on local `Node v26.14.0`; avoids Python environment weight and builds custom tables, callouts, and charts cleanly. |
| **DOCX Rules & Co-Authoring** | [`anthropics/skills`](https://github.com/anthropics/skills) | 206,734 | Apache-2.0 (`skills/docx`) | Provides `skills/docx/SKILL.md` OOXML layout guardrails and `skills/doc-coauthoring/SKILL.md` 3-stage refinement workflow. |
| **Humanizer Rules (Structural)** | [`blader/humanizer`](https://github.com/blader/humanizer) | 79,205 | MIT | Version `4.0.0` defines 26 structural tells across 6 categories (staging, rhythm by rule, inflation, formatting, leftovers, wrong reader). |
| **Humanizer CLI & Fact Diff** | [`Aboudjem/humanizer-skill`](https://github.com/Aboudjem/humanizer-skill) | 345 | MIT | 55 patterns, deterministic `metrics.js` (0 to 100 AI-tell score), `always-on-templates.md`, and `facts.js` fact-preservation diffing. |
| **Humanizer Fast Regex Gate** | [`haidrrrry/humanize-ai-writing`](https://github.com/haidrrrry/humanize-ai-writing) | 32 | MIT | Zero-dependency `humanize-check.mjs` runs in `<10 ms` on Node 26 as a post-generation regex blocker. |
| **Template DOCX Fallback** | [`python-openxml/python-docx`](https://github.com/python-openxml/python-docx) | 5,786 | MIT | `python-docx 1.2.0` paired optionally with `elapouya/python-docx-template` (`2,744★`, LGPL-2.1) if fixed `.docx` brand templates are needed. |
| **Python Bootstrapper** | [`astral-sh/uv`](https://github.com/astral-sh/uv) | 93,172 | Apache-2.0 | Single-binary Python 3.12 + dependency installer respecting `UV_CACHE_DIR` and `UV_PYTHON_INSTALL_DIR` on `D:`. |

### 3.2 Skill Implementation Nuances Caught During Source Audit

Reading the actual source files inside these repositories caught four bugs that would have broken on Windows or corrupted Indian financial numbers:
- **`Aboudjem/humanizer-skill` (`cli/lib/facts.js` line 137):** The numeric regex `\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b` parses Western thousands grouping (`1,000,000`) and breaks Indian lakh/crore comma formatting (`1,32,133` or `1,45,880`). Our workbench extends `facts.js` with `\b\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?\b` plus `₹`, `Cr`, and `Lakh` unit extraction so Indian competition numbers never get silently mutated.
- **`haidrrrry/humanize-ai-writing` (`bin/humanize-check.mjs`):** Exits non-zero cleanly for CI/pipeline gating (lines 71 to 104), yet line 34 bans every occurrence of `"rather" + " than"` and line 25 flags curly quotes. Relax that phrase check from hard-block to warning inside factual comparisons, and strip curly quotes to straight quotes before checking.
- **`anthropics/skills` (`skills/docx/SKILL.md`):** Defaults to A4 page size unless `12240 x 15840` DXA is set for US Letter; requires dual `columnWidths` plus per-cell `WidthType.DXA` widths; requires `ShadingType.CLEAR` instead of `SOLID`; bans literal bullet glyphs and `\n` inside runs; and assumes Linux `soffice` and `pdftoppm` for visual verification. Since LibreOffice and Poppler are absent locally, validate OOXML integrity via pure Python XML/XSD inspection (`zipfile` + `xml.etree` / `lxml` checks) and strip ZIP directory entries (`*/`) so cloud/desktop Word opens cleanly.
- **`Canva PDF` Extraction Quirk:** E-Cell SIT's `Annual Report.pdf` (`37.88 MB`, authored in Canva by Vivek Upadhyay) mixes valid `/ToUnicode` CMaps with compressed Flate streams and full-page poster `/XObject` graphics (e.g., Page 26 `TEAMS` and Page 39 `Think Fusion` poster). Never rely on naive `endstream` string scanning or pure text extraction; parse using `PyMuPDF` + `Docling` and trigger `GLM-OCR` / `Qwen3.5-4B` automatically whenever a page has `<80` extracted characters or image coverage `>60%`.

### 3.3 Evaluated and Rejected Repositories (Verified Why Excluded)

| Repository | Stars | License | Why Excluded from Core NEC Workbench |
| :--- | ---: | :--- | :--- |
| [`infiniflow/ragflow`](https://github.com/infiniflow/ragflow) | 95,421 | Apache-2.0 | Requires multi-container Docker stack (Elasticsearch/Infinity/MinIO/MySQL); violates single-click `start.bat` and 12 to 16 GB RAM limits. |
| [`langgenius/dify`](https://github.com/langgenius/dify) | 162,792 | Apache-2.0 (Mod.) | Docker-heavy microservice orchestration; excessive overhead for a personal local competition workbench. |
| [`open-webui/open-webui`](https://github.com/open-webui/open-webui) | 160,754 | Open WebUI License | Clause 4 imposes branding lock (>50 users / 30 days) and heavy browser/Node/Python state lacking automated DOCX validation and anti-slop rewrite gates. |
| [`Mintplex-Labs/anything-llm`](https://github.com/Mintplex-Labs/anything-llm) | 69,077 | MIT | Polished desktop wrapper (`LanceDB` + `.exe`), yet lacks programmatic `dolanmiu/docx` export, fact-diff guardrails, and Indian unit verification. |
| [`Cinnamon/kotaemon`](https://github.com/Cinnamon/kotaemon) | 25,956 | Apache-2.0 | Has `run_windows.bat`, yet relies on Gradio UI and legacy retrieval flows without automated DOCX generation or humanizer scoring. |
| [`khoj-ai/khoj`](https://github.com/khoj-ai/khoj) | 38,414 | **AGPL-3.0** | Strong local assistant, rejected due to AGPL copyleft and heavier Django/Postgres footprint. |
| [`onyx-dot-app/onyx`](https://github.com/onyx-dot-app/onyx) | 33,749 | MIT / EE | Enterprise search suite requiring Postgres/Vespa/Redis services; overkill for single-laptop offline competition runs. |
| [`zylon-ai/private-gpt`](https://github.com/zylon-ai/private-gpt) | 57,678 | Apache-2.0 | Slower LlamaIndex wrapper; adds abstraction overhead without native hybrid BM25 + MiniLM rerank + DOCX build. |
| [`run-llama/llama_index`](https://github.com/run-llama/llama_index) | 53,212 | MIT | Unneeded abstraction latency over direct `FastEmbed + LanceDB` (`~15 ms` retrieval vs `100+ ms` pipeline overhead). |
| [`langchain-ai/langgraph`](https://github.com/langchain-ai/langgraph) | 46,121 | MIT | Over-engineered graph runtime for a fast deterministic 4-stage RAG-to-DOCX pipeline. |
| [`BerriAI/litellm`](https://github.com/BerriAI/litellm) | 64,918 | MIT / Enterprise | Proxy layer adds memory and latency when talking directly to local `llama-server` OpenAI endpoints. |
| [`datalab-to/marker`](https://github.com/datalab-to/marker) | 41,233 | Apache-2.0 / RAIL-M | High OCR accuracy, yet GPU vision weights fight `Qwen3.5-4B` for 4 GB VRAM unless run completely offline. |
| [`qdrant/qdrant`](https://github.com/qdrant/qdrant) | 35,976 | Apache-2.0 | Requires running a separate server binary; embedded `LanceDB` provides HNSW vector + Tantivy BM25 in-process. |
| [`HKUDS/LightRAG`](https://github.com/HKUDS/LightRAG) | 41,102 | MIT | Knowledge-graph indexing requires dozens of LLM extraction calls per document, taking hours on a 4B local model. |

---

## 4. Competition Knowledge Coverage & Zero-Hallucination Design

The companion document [02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md](file:///d:/NEC%20AI%20WORKBENCH/02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md) supplies the pre-structured RAG corpus covering:
1. **E-Cell SIT (Saffrony Institute of Technology, Linch, Mehsana, Gujarat):** Complete institutional history, Mission/Vision, NEC 2023 **18th National Rank**, **Team Pratyasha** 2022 to 2024 rosters with LinkedIn links, Faculty & Jury bios, `Think Fusion 2024` (`Nov 23, 2024`, `₹20,500` budget, 350 attendees), `Eureka! 2024` winners (`Team Pixel`, `Team Aarogya Mitra`, `Team WaveX`), `EDENPOD` (`Past_year_Winner.pptx`), `Eureka! 2026` (`Aug 24, 2026`, 30 problem statements across 11 categories, and full pitch deck financials for `Skillbridge`, `Autonomous Farming Robot`, and `IntervAI`).
2. **38 Verified Indian & Global Case Studies (2024 to 2026):** Timestamped FY25/FY26 revenue, profitability, unit economics, market shares, governance failures, and strategic moats across Quick Commerce (`Eternal/Blinkit`, `Zepto`, `Swiggy Instamart`, `Dunzo`), Fintech & DPI (`Paytm`, `PhonePe`, `Razorpay`, `Zerodha`, `CRED`, `NPCI/UPI`), Mobility & EV (`Tata Motors vs Mahindra vs MG`, `Ather Energy`, `Ola Electric`, `Rapido`, `BluSmart/Gensol`, `IndiGo`, `BYD vs Toyota`, `Tesla`), Consumer, EdTech & Retail (`Meesho`, `Lenskart`, `Nykaa`, `Honasa/Mamaearth`, `boAt`, `Flipkart`, `OYO`, `DMart`, `GoMechanic`, `Amul`, `ITC e-Choupal`, `PhysicsWallah`, `BYJU'S`), and Global Tech & Classics (`NVIDIA`, `OpenAI vs Anthropic`, `DeepSeek`, `Alphabet/Google`, `Microsoft`, `TSMC`, `Amazon`, `Apple`, `Netflix`, `Airbnb`, `Starbucks`, `Blockbuster`, `Kodak`).

### 4.1 How the RAG Layer Stops Hallucination Under Pressure

- **Fact Tagging Rule:** Every claim returned by the model carries an inline origin tag during drafting (stripped or rendered cleanly as subtle source footnotes in final prose): `[RAG: chunk_id]` for retrieved database facts, `[ECELL: source]` for E-Cell SIT records, `[IMAGE: region]` for values read directly from an uploaded chart or slide, and `[ASSUMPTION]` for explicit competition estimates.
- **Refusal Gate:** If a prompt asks for a company metric, date, or team detail absent from retrieved chunks and attached images, the prompt forces an immediate stop: `"Missing from verified knowledge base: [exact metric]. Provide the source snippet or confirm whether to model this as an explicit assumption."`
- **No Blended Years or Entities:** Quick-commerce numbers never mix Blinkit's post-inventory-shift GAAP revenue (`₹37,779 Cr` FY26) with Swiggy Instamart's marketplace take-rate revenue (`₹3,859 Cr` FY26) without explicitly noting the accounting shift.

---

## 5. Unseen / Self-Created Case Study Master Playbook

NEC rounds frequently throw curveballs: a fictional startup prompt, a regional Gujarat MSME turnaround, or a 60-minute live problem statement where pre-memorized cases only serve as analogies. Use this structured workflow inside the workbench whenever an unseen prompt arrives.

### 5.1 The 15-Minute Competition Triage Sprint

| Window | Action in AI Workbench | Required Output |
| :--- | :--- | :--- |
| **0:00 to 3:00** | Upload problem statement PDF/photo; prompt model in **Deep Mode** to extract hard constraints, target user, geography, capital limit, and judging rubric. | Locked problem brief + missing data list. |
| **3:00 to 6:00** | Run hybrid RAG query for **2 Indian + 1 Global analogous case** (e.g., rural agritech -> `ITC e-Choupal` + `Team Falcon`; hyperlocal gig marketplace -> `Skillbridge` + `Rapido`; hardware+SaaS -> `EDENPOD` + `Apple`). | Verified benchmark anchors (CAC, gross margin, payback, churn). |
| **6:00 to 11:00** | Build a **MECE Issue Tree** + 3-scenario unit economics table (Bear / Base / Bull) clearly flagging every `[ASSUMPTION]`. | Quantified recommendation + sensitivity table. |
| **11:00 to 15:00** | Export executive `.docx` brief via Node `docx` builder -> inspect `humanize-check.mjs` + `facts.js` -> rehearse top 5 adversarial judge questions. | Print-ready executive submission + Q&A defense crib sheet. |

### 5.2 MECE Diagnostic Trees for All Six Case Archetypes

1. **Profitability Drop:** `Profit = Revenue (Price x Volume x Mix) - Costs (Fixed + Variable)`. Check first whether gross margin compressed (input inflation, discounting, inventory write-offs) or contribution margin stayed healthy while CAC / dark-store / fixed overhead blew up (`Swiggy Instamart` vs `DMart` logic).
2. **Market Entry (India Tier-1 vs Tier-2/3):** Validate `TAM -> SAM -> SOM` bottom-up (`Target Households x Adoption % x Annual ARPU`), regulatory moat (RBI, SEBI, DPDP Act 2023, FSSAI), distribution friction (`Honasa Project Neev` distributor reset lesson), and local willingness-to-pay (`PhysicsWallah` ₹4k vs `BYJU'S` ₹50k+ lesson).
3. **New Product / Startup Pitch (Eureka! Format):** Prove 4 items within 3 minutes: (a) acute quantified pain (`Team Falcon` 30 to 50% crop loss from labor shortage), (b) why existing substitutes fail, (c) transparent Bill of Materials / landed unit cost (`₹53K` BOM + `₹7K` assembly = `₹60K`) and gross margin `>50%`, (d) realistic ask tied to 18-month milestone runway (`₹35L` for 20 pilot units).
4. **Pricing & Monetization Pivot:** Contrast freemium/subscription (`IntervAI` 60%+ margin target), marketplace take-rate (`Skillbridge` 5 to 15% tiered fee, 0% peer swap), SaaS subscription (`Zoho` bootstrapped pricing stability), and hybrid hardware + recurring consumable (`EDENPOD` ₹3,000-5,000 hardware + ₹299-2,999 subscriptions).
5. **Growth Stagnation & Retention:** Separate acquisition decay (rising paid CAC, channel saturation) from cohort decay (Month-3 churn, low repeat frequency). Compare paid-marketing trap (`CRED` / early quick commerce) against zero-CAC organic loops (`Zerodha` education / `Amul` cooperative supply).
6. **Turnaround & Governance Crisis:** Isolate core unit economics from balance-sheet fraud or debt bloat (`GoMechanic` post-restructuring EBITDA turnaround at `₹210 Cr` vs `BluSmart/Gensol` terminal EV loan diversion). Cut unprofitable geographies early (`Instamart` exiting ~10 tier-2/3 cities in late 2026) and protect cash runway (`>=18 months`).

### 5.3 Core Unit Economics & Sanity-Check Formula Sheet

| Metric | Formula | Healthy Indian Benchmark Range |
| :--- | :--- | :--- |
| **Contribution Margin (CM1 / CM2)** | `CM1 = Net Revenue - COGS - Direct Fulfillment`; `CM2 = CM1 - Performance Marketing` | D2C / Consumer: `CM1 50-65%`, `CM2 15-25%`; Quick Commerce: `CM1 16-22%` |
| **LTV : CAC Ratio** | `(ARPU x Gross Margin % x Avg Lifespan Months) / Blended CAC` | Minimum **`>= 3.0x`** (`>= 4.0x` for B2B SaaS) |
| **CAC Payback Period** | `Blended CAC / (Monthly ARPU x Gross Margin %)` | Consumer/SMB: **`<= 6 to 9 months`**; B2B SaaS: **`<= 12 to 15 months`** |
| **Dark Store / Retail Breakeven** | `Fixed Monthly Store Opex / (Avg Order Value x CM1 % - Delivery Cost/Order)` | Quick Commerce: `~1,000 to 1,400 orders/day/store` at `₹450 to ₹650` AOV |
| **Burn Multiple** | `Net Cash Burn / Net New ARR Added` | `< 1.0x` exceptional; `1.0x to 1.5x` strong; `> 2.5x` unsustainable |

### 5.4 Adversarial Judge Defense Matrix (Ready for Live Q&A)

| Likely Judge Attack | Failure Pattern to Avoid | Winning Evidence-First Defense |
| :--- | :--- | :--- |
| *"Your TAM slide is huge, how do you get the first 1,000 customers without burning cash?"* | Citing top-down billion-dollar market reports. | Show bottom-up SOM: name exact pilot channel, expected conversion rate, CAC per pilot user, and 90-day payback path. |
| *"What stops Blinkit / Reliance / Amazon from copying this in six months?"* | Claiming *"we have first-mover advantage"* or *"patented AI"*. | Name non-replicable friction: localized supply lock-in (`Amul`), proprietary dataset workflow, switching costs (`Zoho`), or negative working capital (`DMart`). |
| *"Why does your financial model break if CAC doubles?"* | Defensive hand-waving. | Admit sensitivity immediately: state exact break-even CAC ceiling (`₹X`) and name the exact mitigation lever (referral loop, B2B institutional bundle, higher AOV SKU). |
| *"How is this different from [existing failure like Dunzo or BYJU'S]?"* | Ignoring past failures. | Contrast directly on unit economics: show exact capital intensity, lower fixed capex per node, or positive contribution margin from Order 1. |

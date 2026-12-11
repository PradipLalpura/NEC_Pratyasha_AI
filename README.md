<div align="center">

<img src="docs/assets/pratyasha-hero.svg" alt="Pratyasha AI Local Competition Workbench Banner" width="100%" />

<br />

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.167-009688?style=for-the-badge&logo=fastapi&logoColor=white)](app/main.py)
[![LanceDB Hybrid](https://img.shields.io/badge/LanceDB-Vector%20%2B%20BM25-F59E0B?style=for-the-badge)](app/rag.py)
[![llama.cpp CUDA](https://img.shields.io/badge/llama.cpp-Qwen3.5%20VLM-14B8A6?style=for-the-badge)](scripts/download_assets.ps1)
[![Node OOXML](https://img.shields.io/badge/Node.js-OOXML%20%2B%20Charts-339933?style=for-the-badge&logo=nodedotjs&logoColor=white)](docx_engine/build_doc.mjs)
[![Anti-Slop Score](https://img.shields.io/badge/Audit%20Score-5%2F100%20Pristine-10B981?style=for-the-badge)](validators/audit_output.mjs)

<h3>Local-First RAG, Multimodal Vision, Anti-Slop Auditing & Executive DOCX Workbench</h3>

<p>
  <a href="#quick-start">Quick Start</a> &bull;
  <a href="#architecture">Pipeline</a> &bull;
  <a href="#hardware-tiers">VRAM Tiers</a> &bull;
  <a href="#competition-playbooks">Playbooks</a> &bull;
  <a href="#verification">Verification</a> &bull;
  <a href="01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md">Strategy Docs</a>
</p>

</div>

---

**Pratyasha AI** runs an end-to-end E-Cell SIT and NEC competition workbench directly on local Windows hardware from a single [start.bat](start.bat) entrypoint. Every vector index entry, language model weight, Python virtual environment, and `.cache` directory stays isolated inside the project root so the OS system drive stays clean.

---

## Architecture

<div align="center">
  <img src="docs/assets/pipeline-flow.svg" alt="Pratyasha AI Five-Stage Deterministic Pipeline" width="100%" />
</div>

<details>
<summary><strong>Expand Interactive Request Routing Diagram (Mermaid)</strong></summary>

```mermaid
flowchart LR
    U[Browser UI :8000] -->|/api/chat/stream| R[Hybrid RAG Engine]
    U -->|Image / Exhibit PNG| V[llama-server VLM :8081]
    R -->|Nomic v1.5 + BM25 + MiniLM| C[Top-6 XML Chunks S1..S6]
    C --> M[Playbook System Kernel]
    V --> M
    M -->|SSE Token Stream| G{Anti-Slop Gate}
    G -->|Tell Count > 0 or Score > 20| P[Fact-Locked Polish]
    P --> G
    G -->|0 Tells / Facts Intact| O[Live Cited Answer]
    O -->|/api/export/docx| D[Matplotlib 300 DPI + OOXML Builder]
    D -->|validate_docx.py| X[Validated .docx Brief]
```

</details>

---

## Core Capabilities

| Subsystem | Implementation | Measured Behavior |
| :--- | :--- | :--- |
| **Hybrid Vector + Keyword RAG** | [app/rag.py](app/rag.py) + [app/ingest.py](app/ingest.py) | `129` indexed chunks (`nomic-embed-text-v1.5-Q`, LanceDB BM25, `ms-marco-MiniLM-L-6-v2` cross-encoder) with parent-child markdown breadcrumbs and Top-6 `[S1]`..`[S6]` citations |
| **Hardware-Adaptive CUDA VLM** | [start.bat](start.bat) + [app/llm.py](app/llm.py) | Probes free VRAM via `nvidia-smi`, boots `llama-server.exe` on `127.0.0.1:8081`, handles `Qwen3.5` chart/poster images via `mmproj-F16`, and hits `35.58-36.51 tok/s` on a `4 GB` RTX 2050 |
| **Fact-Locked Anti-Slop Audit** | [validators/audit_output.mjs](validators/audit_output.mjs) + [app/main.py](app/main.py) | Scores burstiness, lexical richness (MATTR), em/en dashes, and banned AI filler phrases; triggers an automatic numeric-locked rewrite when tells exceed zero |
| **Automated Executive DOCX** | [app/docx_service.py](app/docx_service.py) + [docx_engine/build_doc.mjs](docx_engine/build_doc.mjs) | Generates dark-accented `300 DPI` Matplotlib charts, structured executive tables, callouts, and validates zipped XML schema rules via [validators/validate_docx.py](validators/validate_docx.py) |
| **Single-Partition Isolation** | [start.bat](start.bat) + [app/config.py](app/config.py) | Pins `UV_CACHE_DIR`, `HF_HOME`, `FASTEMBED_CACHE_PATH`, `MPLCONFIGDIR`, `npm`, and `TMP` inside `.cache/` so zero gigabytes spill onto `C:\` |

---

<h2 id="hardware-tiers">Hardware VRAM Tiers</h2>

[start.bat](start.bat) reads live free VRAM before launching `llama-server.exe` and falls back automatically if the primary quantization file is missing:

| Tier | Free VRAM Threshold | Quantized Model + Vision Projector | Context Window | Intended Hardware |
| :--- | :--- | :--- | :--- | :--- |
| **Tier A** | `>= 4900 MiB` | `Qwen3.5-4B-Q4_K_M.gguf` + `mmproj-Qwen3.5-4B-F16.gguf` | `16,384` tokens | RTX 3050 `6 GB` laptop |
| **Tier B** | `>= 3300 MiB` | `Qwen3.5-4B-IQ4_XS.gguf` + `mmproj-Qwen3.5-4B-F16.gguf` | `8,192` tokens | RTX 2050 / 3050 `4 GB` laptop |
| **Tier C** | `< 3300 MiB` | `Qwen3.5-2B-Q8_0.gguf` + `mmproj-Qwen3.5-2B-F16.gguf` | `8,192` tokens | Tight VRAM / CPU-offload fallback |

---

<h2 id="competition-playbooks">Built-In Playbooks & Knowledge Corpus</h2>

| Mode ID | Purpose During Competition | Key Behavior |
| :--- | :--- | :--- |
| `sprint_qa` | Rapid fact lookup & rebuttal prep | Fast zero-think answers locked strictly to retrieved `[S1]`..`[S6]` snippets |
| `deep_case` | Structured multi-metric benchmarking | Deep reasoning budget (`512` tokens) comparing unit economics and cohorts |
| `unseen_sprint` | 15-minute unseen case frameworking | Marks inferred estimates inline as `[ASSUMPTION]` for Bear, Base, and Bull cases |
| `eureka_pitch` | Pitch ask & runway stress-testing | Evaluates capital allocation and milestone feasibility against Eureka! 2026 cohorts |
| `judge_simulator` | Q&A defense rehearsal | Generates adversarial investor/jury questions with direct empirical replies |
| `humanizer` | Anti-slop editorial rewrite | Removes AI cliches and em/en dashes while checking number/date preservation |
| `image_extract` | Exhibit, slide, & chart OCR | Extracts exact table values and axes from uploaded PNGs/JPEGs |

<details>
<summary><strong>Indexed Local Knowledge Sources</strong></summary>

- [02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md](02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md): Verified Indian Quick Commerce (`FY26` cohort figures for Blinkit and Zepto) plus E-Cell SIT NEC 2023/2024 historical records.
- [ecell_annual_report_2024_25_extract.md](data/ecell/ecell_annual_report_2024_25_extract.md): Decoded E-Cell SIT `2024-25` Annual Report milestones and financial allocations.
- [ecell_annual_report_posters_ocr.md](data/ecell/ecell_annual_report_posters_ocr.md): VLM-extracted Think Fusion `2024` schedule and event poster text.
- [eureka2026_problem_statements.md](data/ecell/eureka2026_problem_statements.md): Complete `30` Eureka! `2026` team pitches, asks, equity terms, and sector breakdowns.

</details>

---

<h2 id="quick-start">Quick Start</h2>

```powershell
# 1. Clone the repository
git clone https://github.com/PradipLalpura/NEC_Pratyasha_AI.git
cd NEC_Pratyasha_AI

# 2. Download CUDA llama-server, FastEmbed ONNX weights, & Qwen3.5 GGUFs
powershell -ExecutionPolicy Bypass -File scripts\download_assets.ps1

# 3. Install Node OOXML builder dependencies
npm --prefix docx_engine install

# 4. Launch the full workbench (creates .venv via uv, warms CUDA, opens UI at :8000)
start.bat
```

1. **Extend E-Cell / LinkedIn Context:** Print any LinkedIn profile (`Ctrl+P -> Save as PDF`) and drop PDFs into [data/ecell/](data/ecell/DROP_ECELL_AND_LINKEDIN_FILES_HERE.txt).
2. **Add Extra Case Decks:** Place `.pdf`, `.pptx`, `.docx`, `.csv`, or `.md` files into [data/cases/](data/cases/DROP_EXTRA_CASE_STUDIES_HERE.txt) or drag them straight onto the UI upload dropzone.

---

## Reference Documentation

- [01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md](01_MODELS_GITHUB_AND_STRATEGY_BIBLE.md): Benchmark selection rationale, reference repositories, and anti-slop doctrine
- [02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md](02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md): Grounded case numbers and E-Cell SIT timeline
- [03_HARNESS_ARCHITECTURE_AND_STACK.md](03_HARNESS_ARCHITECTURE_AND_STACK.md): Local RAG schema, prompt architecture, and Windows partition layout

---

<h2 id="verification">Verification</h2>

```powershell
# Python unit tests (chunking, VRAM selection, think-tag parsing, OOXML checks)
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v

# Node unit tests (anti-slop scorer, fact diff preservation, DOCX binary build)
node --test tests\test_pratyasha_node.mjs

# Validate prose quality across any Markdown file or draft
node validators\audit_output.mjs README.md

# Validate generated OOXML .docx structure
.venv\Scripts\python.exe -m validators.validate_docx path\to\brief.docx
```

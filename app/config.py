"""Central configuration, D: partition cache isolation, and hardware probing."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import psutil

ROOT_DIR = Path(os.environ.get("PRATYASHA_ROOT", Path(__file__).resolve().parent.parent)).resolve()
CACHE_DIR = ROOT_DIR / ".cache"
DATA_DIR = ROOT_DIR / "data"
ECELL_DIR = DATA_DIR / "ecell"
CASES_DIR = DATA_DIR / "cases"
OCR_CACHE_DIR = DATA_DIR / "ocr_cache"
LANCEDB_DIR = DATA_DIR / "lancedb"
MODELS_DIR = ROOT_DIR / "models"
BIN_DIR = ROOT_DIR / "bin"
EXPORTS_DIR = ROOT_DIR / "exports"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DOCX_ENGINE_SCRIPT = ROOT_DIR / "docx_engine" / "build_doc.mjs"
AUDIT_SCRIPT = ROOT_DIR / "validators" / "audit_output.mjs"
MANIFEST_PATH = DATA_DIR / "ingest_manifest.json"
COMPENDIUM_PATH = ROOT_DIR / "02_CASE_STUDIES_AND_ECELL_SIT_COMPENDIUM.md"

# Enforce D:\ / workbench cache isolation even when launched directly via uvicorn
_CACHE_ENV = {
    "UV_CACHE_DIR": CACHE_DIR / "uv",
    "UV_PYTHON_INSTALL_DIR": CACHE_DIR / "python",
    "HF_HOME": CACHE_DIR / "hf",
    "FASTEMBED_CACHE_PATH": CACHE_DIR / "fastembed",
    "OLLAMA_MODELS": CACHE_DIR / "ollama",
    "MPLCONFIGDIR": CACHE_DIR / "mpl",
    "TMP": CACHE_DIR / "tmp",
    "TEMP": CACHE_DIR / "tmp",
}
for _dir in [CACHE_DIR, DATA_DIR, ECELL_DIR, CASES_DIR, OCR_CACHE_DIR, LANCEDB_DIR, MODELS_DIR, BIN_DIR, EXPORTS_DIR, *_CACHE_ENV.values()]:
    _dir.mkdir(parents=True, exist_ok=True)
for _key, _val in _CACHE_ENV.items():
    os.environ.setdefault(_key, str(_val))

LLAMA_SERVER_URL = os.environ.get("PRATYASHA_LLAMA_URL", "http://127.0.0.1:8081")
OLLAMA_URL = os.environ.get("PRATYASHA_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_DEFAULT_MODEL = os.environ.get("PRATYASHA_OLLAMA_MODEL", "qwen3.5:4b")
OLLAMA_OCR_MODEL = os.environ.get("PRATYASHA_OCR_MODEL", "glm-ocr:q8_0")

EMBED_MODEL = "nomic-ai/nomic-embed-text-v1.5-Q"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
LANCE_TABLE_NAME = "pratyasha_chunks"


def probe_gpu() -> dict[str, Any]:
    """Query nvidia-smi for GPU name, total VRAM, used VRAM, and free VRAM."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
        ).strip()
        first = out.splitlines()[0]
        parts = [p.strip() for p in first.split(",")]
        name = parts[0]
        used, free, total = int(float(parts[1])), int(float(parts[2])), int(float(parts[3]))
        return {"present": True, "name": name, "used_mib": used, "free_mib": free, "total_mib": total}
    except Exception:
        return {"present": False, "name": "CPU Only / No NVIDIA GPU", "used_mib": 0, "free_mib": 0, "total_mib": 0}


def select_vram_tier(free_mib: int) -> dict[str, Any]:
    """Select exact Qwen3.5 quantization tier matching available VRAM."""
    if free_mib >= 4900:
        return {
            "tier": "A",
            "label": "6 GB VRAM Sweet Spot",
            "model_filename": "Qwen3.5-4B-Q4_K_M.gguf",
            "mmproj_filename": "mmproj-Qwen3.5-4B-F16.gguf",
            "ctx_size": 16384,
        }
    if free_mib >= 3300:
        return {
            "tier": "B",
            "label": "4 GB VRAM Precision Fit",
            "model_filename": "Qwen3.5-4B-IQ4_XS.gguf",
            "mmproj_filename": "mmproj-Qwen3.5-4B-F16.gguf",
            "ctx_size": 8192,
        }
    return {
        "tier": "C",
        "label": "Low VRAM Safe Fallback",
        "model_filename": "Qwen3.5-2B-Q8_0.gguf",
        "mmproj_filename": "mmproj-Qwen3.5-2B-F16.gguf",
        "ctx_size": 8192,
    }


def probe_system_telemetry() -> dict[str, Any]:
    """Return full GPU, RAM, disk, and model asset readiness telemetry."""
    gpu = probe_gpu()
    tier_env = os.environ.get("PRATYASHA_VRAM_TIER")
    tier = select_vram_tier(gpu["free_mib"])
    if tier_env in {"A", "B", "C"}:
        tier["active_launch_tier"] = tier_env
    else:
        tier["active_launch_tier"] = tier["tier"]

    vm = psutil.virtual_memory()
    disk_root = shutil.disk_usage(ROOT_DIR)
    disk_c = shutil.disk_usage("C:\\") if os.name == "nt" and Path("C:\\").exists() else disk_root

    model_path = MODELS_DIR / tier["model_filename"]
    mmproj_path = MODELS_DIR / tier["mmproj_filename"]
    llama_bin = BIN_DIR / ("llama-server.exe" if os.name == "nt" else "llama-server")

    return {
        "gpu": gpu,
        "vram_tier": tier,
        "ram": {
            "total_gib": round(vm.total / (1024**3), 2),
            "available_gib": round(vm.available / (1024**3), 2),
            "used_percent": vm.percent,
        },
        "disk": {
            "workbench_drive": ROOT_DIR.drive or str(ROOT_DIR),
            "workbench_free_gib": round(disk_root.free / (1024**3), 2),
            "c_free_gib": round(disk_c.free / (1024**3), 2),
        },
        "assets": {
            "llama_server_installed": llama_bin.is_file(),
            "primary_model_installed": model_path.is_file(),
            "mmproj_installed": mmproj_path.is_file(),
            "docx_engine_installed": (ROOT_DIR / "docx_engine" / "node_modules" / "docx" / "package.json").is_file(),
        },
    }

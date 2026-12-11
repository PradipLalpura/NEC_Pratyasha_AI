r"""Live GPU throughput & VRAM stability benchmark for Pratyasha AI.

Run via:
    .venv\Scripts\python.exe scripts\benchmark_gpu.py
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request

LLAMA_URL = "http://127.0.0.1:8081/v1/chat/completions"


def read_vram() -> dict[str, int]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
        ).strip()
        used, free, total = [int(x.strip()) for x in out.splitlines()[0].split(",")]
        return {"used_mib": used, "free_mib": free, "total_mib": total}
    except Exception:
        return {"used_mib": 0, "free_mib": 0, "total_mib": 0}


def run_prompt(prompt: str, enable_thinking: bool, max_tokens: int = 160) -> dict:
    payload = {
        "model": "pratyasha-local",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    req = urllib.request.Request(
        LLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    usage = data.get("usage", {})
    timings = data.get("timings", {})
    msg = data["choices"][0]["message"]
    content = msg.get("content") or msg.get("reasoning_content") or ""
    comp_tokens = usage.get("completion_tokens", 0)
    pred_tps = timings.get("predicted_per_second") or (comp_tokens / max(elapsed, 1e-6))
    return {
        "thinking": enable_thinking,
        "elapsed_s": round(elapsed, 2),
        "completion_tokens": comp_tokens,
        "tok_per_sec": round(pred_tps, 2),
        "vram": read_vram(),
        "preview": content[:140].replace("\n", " "),
    }


def main() -> None:
    print("Baseline VRAM:", read_vram())
    for mode in (False, True):
        res = run_prompt(
            "Compare Blinkit FY26 revenue (Rs 37,779 Cr) with Swiggy Instamart FY26 revenue (Rs 3,859 Cr) in 3 crisp sentences.",
            enable_thinking=mode,
        )
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

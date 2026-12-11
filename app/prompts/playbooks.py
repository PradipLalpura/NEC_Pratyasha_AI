"""Competition playbooks and prompt composer for Pratyasha AI."""

from __future__ import annotations

from app.config import PROMPTS_DIR


def _read_prompt(name: str) -> str:
    return (PROMPTS_DIR / name).read_text(encoding="utf-8").strip()


PLAYBOOKS: dict[str, dict[str, str]] = {
    "sprint_qa": {
        "label": "Sprint Q&A",
        "mode": "sprint",
        "instruction": (
            "Answer with speed and surgical precision for live NEC Q&A. "
            "Lead immediately with the exact number, decision, or entity answer in the first sentence. "
            "Use compact tables when comparing two or more companies. Keep output tight and scannable."
        ),
    },
    "deep_case": {
        "label": "Deep Case Analysis",
        "mode": "deep",
        "instruction": (
            "Produce a partner-grade strategic breakdown: (1) Direct Verdict, (2) Financial & Unit Economics Table, "
            "(3) Competitive Moat vs Failure Drivers, (4) Actionable Recommendation with clear sensitivity risks."
        ),
    },
    "unseen_sprint": {
        "label": "15-Min Unseen Case Sprint",
        "mode": "deep",
        "instruction": (
            "The user is tackling an unseen or self-created live competition prompt. Execute this 4-step sprint:\n"
            "1. Extract Constraints: target segment, geography, capital limit, and core bottleneck.\n"
            "2. Analogous Case Anchors: pull 2 Indian and 1 Global comparable cases from <source> blocks to anchor realistic CAC, gross margin, and payback.\n"
            "3. MECE Diagnostic & 3-Scenario Economics: output a Bear / Base / Bull Markdown table. Write the literal tag [ASSUMPTION] beside every estimated input or projected figure.\n"
            "4. Top 3 Judge Attacks & Rebuttals: preempt the hardest investor/jury questions."
        ),
    },
    "eureka_pitch": {
        "label": "Eureka! Pitch Stress-Test",
        "mode": "deep",
        "instruction": (
            "Evaluate this startup concept against the E-Cell SIT Eureka! 2026 judging rubric "
            "(3 to 5 min pitch window, 7 to 10 min Q&A, 5-6 slides + 1 optional prototype, SIT+NEC logos required). "
            "Benchmark financials against past SIT winners (Skillbridge ₹15L/5%, Autonomous Farming Robot BOM ₹53K / ₹60K landed / ₹35L ask, "
            "IntervAI ₹7L seed / ₹10L/20% ask, EDENPOD ₹35L/20%). Identify weak unit economics, BOM gaps, and regulatory hurdles."
        ),
    },
    "judge_simulator": {
        "label": "Judge Q&A Simulator",
        "mode": "sprint",
        "instruction": (
            "Act as an adversarial NEC / Eureka! jury panel combining CA financial rigor (Dhiren Parekh style) and deep-tech skepticism "
            "(Uday Trivedi / Akshay Kansara style). Output the 5 toughest questions judges will ask on this topic, followed immediately by crisp, "
            "number-backed winning rebuttals."
        ),
    },
    "humanizer": {
        "label": "Prose Humanizer",
        "mode": "sprint",
        "instruction": (
            "Rewrite the user's draft prose so it reads like a sharp human writer while keeping 100% of numbers, dates, names, and facts intact. "
            "Eliminate every AI-slop tell, em dash, banned word, and filler sentence."
        ),
    },
    "image_extract": {
        "label": "Visual Exhibit Extractor",
        "mode": "sprint",
        "instruction": (
            "Read every visible number, label, axis, header, and annotation in the attached image accurately. "
            "Output the extracted [IMAGE] table once, then add at most 3 short, distinct bullet takeaways and stop immediately. "
            "Never repeat sentences or loop over the same metrics."
        ),
    },
}


def build_system_prompt(playbook_id: str = "sprint_qa") -> str:
    """Assemble Kernel + Humanizer + Playbook system instruction."""
    kernel = _read_prompt("kernel.txt")
    humanizer = _read_prompt("humanizer.txt")
    pb = PLAYBOOKS.get(playbook_id, PLAYBOOKS["sprint_qa"])
    return (
        f"{kernel}\n\n"
        f"{humanizer}\n\n"
        f"ACTIVE PLAYBOOK ({pb['label']}):\n{pb['instruction']}"
    )

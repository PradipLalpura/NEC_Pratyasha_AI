"""High-DPI Matplotlib executive chart builder for DOCX exhibits."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from app.config import CACHE_DIR

PALETTE = ["#1B365D", "#0F766E", "#D97706", "#475569", "#2563EB"]


def render_chart_png(spec: dict[str, Any]) -> Path | None:
    """Render one chart_spec dict to a 300 DPI PNG inside .cache/tmp."""
    labels = [str(x) for x in (spec.get("labels") or [])]
    series_list = spec.get("series") or []
    if not labels or not series_list:
        return None

    kind = str(spec.get("kind") or "bar").lower()
    title = str(spec.get("title") or "Comparison Exhibit")
    x_label = str(spec.get("x_label") or "")
    y_label = str(spec.get("y_label") or "")

    fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=300)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    try:
        if kind == "horizontal_bar":
            vals = [float(v) for v in series_list[0].get("values", [])[: len(labels)]]
            y_pos = list(range(len(vals)))
            bars = ax.barh(y_pos, vals, color=PALETTE[0], height=0.55)
            ax.set_yticks(y_pos)
            ax.set_yticklabels(labels[: len(vals)], fontsize=8.5, color="#1E293B")
            ax.invert_yaxis()
            for bar in bars:
                w = bar.get_width()
                ax.text(w * 1.01, bar.get_y() + bar.get_height() / 2, f"{w:,.1f}", va="center", fontsize=8, color="#1E293B")
        elif kind == "line":
            for idx, ser in enumerate(series_list[:4]):
                vals = [float(v) for v in ser.get("values", [])[: len(labels)]]
                ax.plot(labels[: len(vals)], vals, marker="o", linewidth=2.2, color=PALETTE[idx % len(PALETTE)], label=ser.get("name", f"Series {idx+1}"))
            if len(series_list) > 1:
                ax.legend(frameon=False, fontsize=8)
        else:
            # bar or grouped_bar
            n_ser = min(len(series_list), 4)
            width = 0.72 / max(n_ser, 1)
            x = list(range(len(labels)))
            for idx in range(n_ser):
                ser = series_list[idx]
                vals = [float(v) for v in ser.get("values", [])[: len(labels)]]
                offsets = [xi + (idx - (n_ser - 1) / 2) * width for xi in x[: len(vals)]]
                bars = ax.bar(offsets, vals, width=width * 0.9, color=PALETTE[idx % len(PALETTE)], label=ser.get("name", f"Series {idx+1}"))
                for bar in bars:
                    h = bar.get_height()
                    ax.text(bar.get_x() + bar.get_width() / 2, h, f"{h:,.1f}", ha="center", va="bottom", fontsize=7.5, color="#1E293B")
            ax.set_xticks(x)
            ax.set_xticklabels(labels, fontsize=8.5, color="#1E293B", rotation=12 if len(labels) > 5 else 0)
            if n_ser > 1:
                ax.legend(frameon=False, fontsize=8)

        ax.set_title(title, fontsize=10.5, fontweight="bold", color="#1B365D", pad=10, loc="left")
        if x_label:
            ax.set_xlabel(x_label, fontsize=8.5, color="#475569")
        if y_label:
            ax.set_ylabel(y_label, fontsize=8.5, color="#475569")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#CBD5E1")
        ax.spines["bottom"].set_color("#CBD5E1")
        ax.tick_params(colors="#475569", labelsize=8)
        ax.grid(axis="y" if kind != "horizontal_bar" else "x", linestyle="--", alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)
        plt.tight_layout()

        out_path = CACHE_DIR / "tmp" / f"chart_{uuid.uuid4().hex[:10]}.png"
        fig.savefig(out_path, dpi=300, facecolor="#FFFFFF")
        return out_path
    except Exception:
        return None
    finally:
        plt.close(fig)

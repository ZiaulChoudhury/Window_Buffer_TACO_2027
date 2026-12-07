#!/usr/bin/env python3
"""Generate Part II Piccolo figures for experiments.tex (PDF + EPS)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent

# Verilator partial run: 128x128, K=3, P=8, 3 height-P bands (2772 windows checked).
BANDS = ["Band 0\n(FILL)", "Band 1\n(STEADY)", "Band 2\n(STEADY)"]
LBUSY = np.array([255, 383, 383])
LIDLE = np.array([3839, 3910, 3910])
FEED_CY = np.array([4076, 4268, 4268])
WINS = np.array([756, 1008, 1008])

# 4x4 smoke (E5c) from piccolo_experiments
SMOKE_BUSY = 8
SMOKE_IDLE = 195


def save(fig: plt.Figure, stem: str) -> None:
    for ext in ("pdf", "eps"):
        fig.savefig(ROOT / f"{stem}.{ext}", bbox_inches="tight")
    plt.close(fig)


def fig_matrix_idle() -> None:
    x = np.arange(len(BANDS))
    w = 0.35
    fig, ax = plt.subplots(figsize=(4.2, 2.8))
    ax.bar(x - w / 2, LBUSY, w, label="Line busy", color="#2ca02c")
    ax.bar(x + w / 2, LIDLE, w, label="Line idle", color="#ff7f0e")
    ax.set_ylabel("FU cycles (per band)")
    ax.set_xticks(x)
    ax.set_xticklabels(BANDS, fontsize=8)
    ax.legend(fontsize=8, loc="upper left")
    ax.set_title(r"$128{\times}128$, $K{=}3$, $P{=}8$: D\$ feed dominates idle", fontsize=9)
    ax.text(
        0.98,
        0.95,
        "Total N=12680 for 2772 windows\n≈4.6 cy/window",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=7,
    )
    fig.tight_layout()
    save(fig, "piccolo_matrix_idle")


def fig_smoke_vs_matrix() -> None:
    labels = ["$4{\\times}4$ smoke\n(4 strips)", "3-band partial\n(384 strips)"]
    busy = [SMOKE_BUSY, int(LBUSY.sum())]
    idle = [SMOKE_IDLE, int(LIDLE.sum())]
    x = np.arange(2)
    w = 0.4
    fig, ax = plt.subplots(figsize=(4.0, 2.6))
    ax.bar(x - w / 2, busy, w, label="Busy", color="#2ca02c")
    ax.bar(x + w / 2, idle, w, label="Idle", color="#ff7f0e")
    ax.set_ylabel("Line-buffer cycles")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.legend(fontsize=8)
    ax.set_title("Idle fraction grows with D\\$-serialized feed", fontsize=9)
    for i, (b, idl) in enumerate(zip(busy, idle)):
        tot = b + idl
        ax.text(i, tot + 50, f"{100 * idl / tot:.0f}% idle", ha="center", fontsize=7)
    fig.tight_layout()
    save(fig, "piccolo_idle_compare")


def main() -> None:
    fig_matrix_idle()
    fig_smoke_vs_matrix()
    print("Wrote piccolo_matrix_idle.{pdf,eps} piccolo_idle_compare.{pdf,eps}")


if __name__ == "__main__":
    main()
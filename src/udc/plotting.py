"""plotting.py
Reusable plotting functions built on matplotlib.
Matches Student C Setup Manual §4.3.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional, Sequence
import matplotlib.pyplot as plt


def _save(fig, out_path: Optional[str]):
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)
    else:
        plt.show()


def line_plot(
    x: Sequence[float],
    y: Sequence[float],
    xlabel: str,
    ylabel: str,
    title: str,
    out_path: Optional[str] = None,
    label: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(x, y, marker="o", markersize=3, label=label)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3)
    if label:
        ax.legend()
    _save(fig, out_path)


def multi_line_plot(
    x: Sequence[float],
    series: Dict[str, Sequence[float]],
    xlabel: str,
    ylabel: str,
    title: str,
    out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for name, y in series.items():
        ax.plot(x, y, marker="o", markersize=3, label=name)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend()
    ax.grid(alpha=0.3)
    _save(fig, out_path)


def bar_chart(
    labels: Sequence[str],
    values: Sequence[float],
    ylabel: str,
    title: str,
    out_path: Optional[str] = None,
    errors: Optional[Sequence[float]] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.bar(labels, values, yerr=errors, capsize=4)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3, axis="y")
    _save(fig, out_path)


def box_plot(
    data: Dict[str, Sequence[float]],
    ylabel: str,
    title: str,
    out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.boxplot(data.values(), tick_labels=list(data.keys()))
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(alpha=0.3, axis="y")
    _save(fig, out_path)


def convergence_plot(
    generations: Sequence[float],
    fitness: Sequence[float],
    converged_at: Optional[int],
    out_path: Optional[str] = None,
):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(generations, fitness, marker="o", markersize=3, color="tab:blue")
    if converged_at is not None:
        ax.axvline(
            converged_at,
            color="tab:red",
            linestyle="--",
            label=f"Converged @ gen {converged_at}",
        )
        ax.legend()
    ax.set_xlabel("Generation")
    ax.set_ylabel("Fitness")
    ax.set_title("Fitness Convergence")
    ax.grid(alpha=0.3)
    _save(fig, out_path)

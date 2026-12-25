"""Optional Google Colab research & benchmarking helper (NON-PRODUCTION).

AWS remains Grounded Studio's primary production infrastructure. Never depend on
Google Colab for customer-facing availability, unattended backend execution, or
confidential briefing processing.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass(frozen=True)
class ColabBenchmarkSpec:
    model_id: str
    resolution: str = "480p"
    frames: int = 49
    fps: int = 24
    steps: int = 18
    seed: int = 42
    max_minutes: int = 15
    data_classification: str = "synthetic-only"


def generate_notebook_json(spec: ColabBenchmarkSpec) -> dict:
    if spec.data_classification != "synthetic-only":
        raise ValueError("Colab bridge permits synthetic-only non-confidential benchmarks")
    if spec.max_minutes > 30:
        raise ValueError("Cap Colab benchmark sessions at 30 minutes")
    cells = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                f"# Grounded Studio — Optional Colab Benchmark: `{spec.model_id}`\n",
                "Non-production research notebook. Synthetic prompts only. Subject to Google Colab ToS.\n",
            ],
        },
        {
            "cell_type": "code",
            "metadata": {},
            "execution_count": None,
            "outputs": [],
            "source": [
                "import torch, time, json\n",
                f"SPEC = {json.dumps(asdict(spec), indent=2)}\n",
                "assert torch.cuda.is_available(), 'Select a GPU runtime in Colab before running'\n",
                "print('GPU:', torch.cuda.get_device_name(0), 'VRAM GB:', round(torch.cuda.get_device_properties(0).total_memory / 1e9, 2))\n",
            ],
        },
    ]
    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
        "cells": cells,
    }


def write_benchmark_notebook(spec: ColabBenchmarkSpec, destination: Path) -> Path:
    nb = generate_notebook_json(spec)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(nb, indent=2), encoding="utf-8")
    return destination

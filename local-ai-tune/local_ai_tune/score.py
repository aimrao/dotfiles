"""Scoring and ranking of benchmark results."""

import json
import math
from dataclasses import dataclass, asdict, field
from typing import Optional


@dataclass
class ScoredConfig:
    config_hash: str = ""
    backend: str = ""
    model_path: str = ""
    params: dict = field(default_factory=dict)
    composite_score: float = 0.0
    scores: dict = field(default_factory=dict)
    rank: int = 0
    summary: str = ""


def normalize(value: float, lower: float, upper: float, invert: bool = False) -> float:
    """Normalize a value to 0-1 range."""
    if upper == lower:
        return 0.5
    normalized = (value - lower) / (upper - lower)
    if invert:
        normalized = 1 - normalized
    return max(0, min(1, normalized))


def score_config(result: dict, weights: Optional[list[float]] = None) -> ScoredConfig:
    """Score a single benchmark result."""
    if weights is None:
        weights = [0.25, 0.25, 0.15, 0.15, 0.10, 0.10]

    prompt_speed = result.get("prompt_processing_ms", 0)
    toks = result.get("tokens_per_second", 0)
    ttft = result.get("ttft_ms", 0)
    vram = result.get("peak_vram_mb", 0)
    ram = result.get("peak_ram_mb", 0)
    pass_rate = 1.0 if (result.get("pass_tool_call") and result.get("pass_compaction")) else 0.0

    w_prompt, w_tok, w_ttft, w_vram, w_ram, w_pass = weights

    return ScoredConfig(
        config_hash=result.get("config_hash", ""),
        backend=result.get("backend", ""),
        model_path=result.get("model_path", ""),
        params=result.get("params", {}),
        scores={
            "prompt_speed": round(prompt_speed, 1),
            "toks_per_sec": round(toks, 2),
            "ttft_ms": round(ttft, 1),
            "peak_vram_mb": vram,
            "peak_ram_mb": ram,
            "pass_rate": pass_rate,
        },
        composite_score=0.0,
        summary="",
    )


def score_all(results: list[dict], weights: Optional[list[float]] = None, top_n: int = 10) -> list[dict]:
    """Score and rank all benchmark results."""
    if not results:
        return []

    if weights is None:
        weights = [0.25, 0.25, 0.15, 0.15, 0.10, 0.10]

    scored = [score_config(r, weights) for r in results]

    # Normalize and compute composite scores
    for sc in scored:
        s = sc.scores
        if not s["toks_per_sec"] and not s["ttft_ms"]:
            sc.composite_score = -1  # Invalid run
            continue

        # Token throughput (higher is better)
        w_tok = weights[1]
        # TTFT (lower is better)
        w_ttft = weights[2]
        # Prompt speed (lower is better)
        w_prompt = weights[0]
        # VRAM efficiency (lower is better, but some VRAM usage is expected)
        w_vram = weights[3]
        # RAM efficiency (lower is better)
        w_ram = weights[4]
        # Tool-call pass rate
        w_pass = weights[5]

        score = 0.0
        if s["toks_per_sec"] > 0:
            score += w_tok * min(1.0, s["toks_per_sec"] / 100)  # Normalize to 100 tok/s
        if s["ttft_ms"] > 0:
            score += w_ttft * max(0, 1 - s["ttft_ms"] / 5000)  # Normalize to 5s TTFT
        if s["prompt_speed"] > 0:
            score += w_prompt * max(0, 1 - s["prompt_speed"] / 10000)
        if s["peak_vram_mb"] > 0:
            score += w_vram * max(0, 1 - s["peak_vram_mb"] / 32768)  # Normalize to 32GB
        if s["peak_ram_mb"] > 0:
            score += w_ram * max(0, 1 - s["peak_ram_mb"] / 65536)  # Normalize to 64GB
        score += w_pass * s["pass_rate"]

        # Penalize errors
        errors = result.get("errors", []) if (result := next((r for r in results if r.get("config_hash") == sc.config_hash), None)) else []
        if errors:
            score *= 0.5 ** len(errors)

        sc.composite_score = round(score, 4)
        sc.summary = (
            f"{s['toks_per_sec']:.1f} tok/s | TTFT {s['ttft_ms']:.0f}ms | "
            f"VRAM {s['peak_vram_mb']}MB | RAM {s['peak_ram_mb']}MB | "
            f"tool{'✓' if s['pass_rate'] else '✗'}"
        )

    # Sort by composite score descending
    scored.sort(key=lambda x: x.composite_score, reverse=True)

    # Assign ranks
    for i, sc in enumerate(scored):
        sc.rank = i + 1

    # Convert to dict for JSON output
    return [asdict(sc) for sc in scored[:top_n]]


def score_from_file(filepath: str, weights: Optional[list[float]] = None, top_n: int = 10) -> list[dict]:
    """Load results from a JSON file and score them."""
    with open(filepath, 'r') as f:
        results = json.load(f)

    if isinstance(results, dict):
        results = results.get("results", [results])

    return score_all(results, weights, top_n)


def score_json(filepath: str, weights=None, top_n=10):
    """Return scored results as JSON string."""
    return json.dumps(score_from_file(filepath, weights, top_n), indent=2)


if __name__ == "__main__":
    import sys
    filepath = sys.argv[1] if len(sys.argv) > 1 else "generated/results.json"
    print(score_json(filepath))

"""CLI argument parsing for local-ai-tune."""

import argparse
import sys
from pathlib import Path

VERSION = "0.2.0"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local-ai-tune",
        description="Use auto for setup, downloads, benchmarking and ranking. Also: models, setup, fetch, bench, report, doctor. Legacy commands below.",
    )

    sub = parser.add_subparsers(dest="command", help="Available commands")

    # --- detect ---
    det = sub.add_parser("detect", help="Detect hardware, OS, and model files")
    det.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON")
    det.add_argument("--deep", action="store_true", help="Deep detect (scan common model dirs)")
    det.add_argument("--model-dir", nargs="+", help="Additional directories to scan for model files")

    # --- probe ---
    prb = sub.add_parser("probe", help="Probe backend support and model compatibility")
    prb.add_argument("--backends", nargs="+", choices=["llama.cpp", "mlx", "exllamav3", "vllm", "sglang", "strata", "basalt"],
                     default=["llama.cpp"], help="Backends to probe")
    prb.add_argument("--models", nargs="+", help="Specific model paths to probe (auto-detect if omitted)")
    prb.add_argument("--dry-run", action="store_true", help="Show what would be probed without executing")
    prb.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON")

    # --- sweep ---
    swp = sub.add_parser("sweep", help="Sweep parameters across backends and models")
    swp.add_argument("--backend", "-b", default="llama.cpp", choices=["llama.cpp", "mlx", "exllamav3", "vllm", "sglang"],
                     help="Backend to sweep")
    swp.add_argument("--model", "-m", help="Model file path")
    swp.add_argument("--ngl-range", nargs=2, type=int, default=[30, 100], metavar=("LO", "HI"),
                     help="GPU layer range to sweep (default: 30-100)")
    swp.add_argument("--ctx-range", nargs=2, type=int, default=[4096, 131072], metavar=("LO", "HI"),
                     help="Context window range to sweep (default: 4096-131072)")
    swp.add_argument("--threads-range", nargs=2, type=int, default=[1, 128], metavar=("LO", "HI"),
                     help="Thread count range to sweep (default: 1-128)")
    swp.add_argument("--skip-runs", action="store_true",
                     help="Generate sweep config without running benchmarks")
    swp.add_argument("--dry-run", action="store_true", help="Show sweep plan without executing")
    swp.add_argument("--json", action="store_true", dest="json_output")

    # --- score ---
    sc = sub.add_parser("score", help="Score and rank benchmark results")
    sc.add_argument("--results", "-r", default="generated/results.json", help="Results file to score")
    sc.add_argument("--top", "-t", type=int, default=10, help="Number of top configs to show")
    sc.add_argument("--weights", nargs="*", default=None,
                    help="Custom scoring weights: prompt_speed:toks:ttft:vram:ram:pass_rate")
    sc.add_argument("--json", action="store_true", dest="json_output")

    # --- guard ---
    gd = sub.add_parser("guard", help="Generate guardrail configuration")
    gd.add_argument("--output", "-o", default="generated/settings.json", help="Output settings path")
    gd.add_argument("--hook-output", default="generated/hook-pre_tool_use.sh", help="Hook script output")
    gd.add_argument("--workspace", default=".", help="Workspace root for guard enforcement")
    gd.add_argument("--json", action="store_true", dest="json_output")

    # --- launcher ---
    lc = sub.add_parser("launcher", help="Generate pinned launcher script")
    lc.add_argument("--config", "-c", default="generated/settings.json", help="Settings file to pin")
    lc.add_argument("--output", "-o", default="generated/launcher.sh", help="Launcher output path")
    lc.add_argument("--json", action="store_true", dest="json_output")

    # --- profile ---
    pf = sub.add_parser("profile", help="Generate per-model optimization profiles")
    pf.add_argument("--results", "-r", default="generated/results.json", help="Benchmark results file")
    pf.add_argument("--output", "-o", default="generated/profiles.json", help="Profile output path")
    pf.add_argument("--json", action="store_true", dest="json_output")

    # --- wrapper ---
    wr = sub.add_parser("wrapper", help="Generate Claude Code environment wrapper")
    wr.add_argument("--settings", default="generated/settings.json", help="Settings file")
    wr.add_argument("--output", "-o", default="generated/claude-env-wrapper.sh", help="Wrapper output")
    wr.add_argument("--json", action="store_true", dest="json_output")

    # --- verify ---
    vr = sub.add_parser("verify", help="Verify installation and rollback check")
    vr.add_argument("--settings", default="generated/settings.json", help="Settings file to verify")
    vr.add_argument("--backup", "-b", default="generated/.backup", help="Backup directory for rollback")
    vr.add_argument("--json", action="store_true", dest="json_output")

    # --- run (full pipeline) ---
    run = sub.add_parser("run", help="Run full detect → probe → sweep → score pipeline")
    run.add_argument("--backend", "-b", default="llama.cpp",
                     choices=["llama.cpp", "mlx", "exllamav3", "vllm", "sglang"],
                     help="Backend to use (default: llama.cpp)")
    run.add_argument("--models", nargs="+", help="Model files to benchmark")
    run.add_argument("--dry-run", action="store_true", help="Show full plan without executing")
    run.add_argument("--guard", action="store_true", help="Generate guardrails alongside benchmarking")
    run.add_argument("--workspace", default=".", help="Workspace root")
    run.add_argument("--json", action="store_true", dest="json_output")

    # Global flags
    parser.add_argument("--version", action="version", version=f"local-ai-tune {VERSION}")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--output-dir", "-O", default="generated", help="Output directory (default: generated/)")

    return parser


def parse_args(argv=None) -> argparse.Namespace:
    parser = build_parser()
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    print(f"local-ai-tune v{VERSION} — command: {args.command or '(none)'}")

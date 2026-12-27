"""Parameter sweep engine for benchmarking local AI backends."""

import json
import math
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, asdict, field
from typing import Optional

from .detect import SystemInfo, detect_system
from .probe import BackendProbe, ModelProbe


@dataclass
class SweepConfig:
    backend: str
    model_path: str
    params: list[dict]
    dry_run: bool = False
    skip_runs: bool = False
    timeout_per_run: int = 300
    warmup_runs: int = 1
    measurement_runs: int = 3


@dataclass
class SweepResult:
    config_hash: str = ""
    backend: str = ""
    model_path: str = ""
    params: dict = field(default_factory=dict)
    prompt_processing_ms: float = 0  # Time to process prompt
    tokens_per_second: float = 0  # Generation speed
    ttft_ms: float = 0  # Time to first token
    peak_vram_mb: int = 0
    peak_ram_mb: int = 0
    oom_recovered: bool = False
    timeout_recovered: bool = False
    pass_tool_call: bool = False  # Claude Code tool-call test
    pass_compaction: bool = False  # Context compaction test
    errors: list[str] = field(default_factory=list)
    raw_output: str = ""


def _generate_sweep_params(backend: str, model_probe: ModelProbe, system: SystemInfo) -> list[dict]:
    """Generate parameter sweep configurations."""
    gpu = system.gpu
    ram = system.ram_total
    threads = system.cpu_threads

    configs = []

    if backend == "llama.cpp":
        # Generate grid sweep
        ngl_values = _generate_sweep_range(model_probe.recommended_ngl, 0, min(gpu.vram_total, 100), 10)
        ctx_values = _generate_sweep_range(model_probe.recommended_ctx, 2048, min(ram // 4, 131072), 8)
        thread_values = _generate_sweep_range(threads, 1, min(threads, 64), 4)
        kv_quant_values = ["f32", "f16", "i8"]
        batch_values = [32, 512, 1024, 2048]
        ubatch_values = [8, 64, 128, 2048]
        fa_values = [True, False]

        for ngl in ngl_values:
            for ctx in ctx_values:
                for threads in thread_values:
                    for kv in kv_quant_values:
                        for batch in batch_values:
                            for ubatch in ubatch_values:
                                for fa in fa_values:
                                    params = {
                                        "-ngl": ngl,
                                        "-c": ctx,
                                        "-t": threads,
                                        "-tb": threads,
                                        "-b": batch,
                                        "-ub": ubatch,
                                        "--kv-" + kv: "",
                                        "--flash-attn": "" if fa else None,
                                        "--no-mmap": True,  # Disable hidden speed hacks in baseline
                                        "--no-mlock": True,
                                        "--log-disable": False,
                                    }
                                    params = {k: v for k, v in params.items() if v is not None}
                                    configs.append(params)

        # Limit sweep space to prevent explosion
        max_configs = 200
        if len(configs) > max_configs:
            # Sample evenly
            step = math.ceil(len(configs) / max_configs)
            configs = configs[::step]

    elif backend == "vllm":
        tp_values = [1, min(gpu.vram_total > 0 and 2 or 1, 8)]
        max_len_values = _generate_sweep_range(model_probe.recommended_ctx, 2048, 131072, 8)
        quant_values = ["fp16", "int8", "fp8"]

        for tp in tp_values:
            for max_len in max_len_values:
                for quant in quant_values:
                    params = {
                        "--tensor-parallel-size": tp,
                        "--max-model-len": max_len,
                        "--quantization": quant,
                        "--enforce-eager": False,
                    }
                    configs.append(params)

    elif backend == "mlx":
        quant_values = [None, "q4", "q8", "kq4"]
        max_tokens_values = [512, 2048, 4096]

        for quant in quant_values:
            for max_tok in max_tokens_values:
                params = {
                    "--max-tokens": max_tok,
                    "--prompt-templates": "auto",
                }
                if quant:
                    params["--quantize"] = quant if quant != "kq4" else "kv"
                    params["--kv-bits"] = 4 if quant == "kq4" else None
                configs.append({k: v for k, v in params.items() if v is not None})

    return configs


def _generate_sweep_range(center: int, lo: int, hi: int, step: int) -> list[int]:
    """Generate a sweep range around a center value."""
    if lo >= hi:
        return [center] if lo == hi else [lo]

    # Clamp center
    center = max(lo, min(hi, center))

    values = []
    # Include center
    values.append(center)

    # Include bounds
    if center != lo:
        values.append(lo)
    if center != hi:
        values.append(hi)

    # Include intermediate values
    for v in range(lo, hi + 1, step):
        if v != center and v not in values:
            values.append(v)

    return sorted(set(values))


def _make_config_hash(backend: str, params: dict) -> str:
    """Generate a hash for a sweep configuration."""
    sorted_params = sorted(params.items())
    param_str = "|".join(f"{k}={v}" for k, v in sorted_params)
    return f"{backend}:{param_str[:80]}"


def _build_llama_cmd(model: str, backend_probe: BackendProbe, params: dict) -> list[str]:
    """Build llama.cpp command from sweep params."""
    cmd = ["llama-server", "--model", model, "--host", "127.0.0.1", "--port", "0"]

    param_map = {
        "-ngl": "--gpu-layers",
        "-c": "--ctx-size",
        "-t": "--threads",
        "-tb": "--threads-batch",
        "-b": "--batch-size",
        "-ub": "--ubatch-size",
        "--flash-attn": "--flash-attn",
        "--no-mmap": "--no-mmap",
        "--no-mlock": "--no-mlock",
    }

    kv_map = {"--kv-f32": "--kv-type", "--kv-f16": "--kv-type", "--kv-i8": "--kv-type", "--kv-i4": "--kv-type"}

    for param, flag in param_map.items():
        if param in params and params[param]:
            cmd.extend([flag, str(params[param])])

    for kv_flag, kv_arg in kv_map.items():
        if kv_flag in params and params[kv_flag]:
            cmd.extend([kv_arg, kv_flag.replace("--kv-", "")])

    cmd.append("--completion")
    cmd.append("--n-predict")
    cmd.append("1")

    return cmd


def _run_benchmark(cmd: list[str], timeout: int = 300, prompt: str = "The quick brown fox jumps over the lazy dog. ") -> dict:
    """Run a single benchmark and collect metrics."""
    result = {
        "ttft_ms": 0,
        "total_ms": 0,
        "prompt_ms": 0,
        "tokens": 0,
        "peak_vram_mb": 0,
        "peak_ram_mb": 0,
        "oom": False,
        "timeout": False,
        "errors": [],
        "raw_output": "",
    }

    start_time = time.time()
    first_token_time = None

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        peak_vram = 0
        peak_ram = 0

        # Try to monitor GPU memory if available
        if shutil.which("nvidia-smi"):
            vram_monitor = subprocess.Popen(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                stdout=subprocess.PIPE,
                text=True,
            )

        for line in proc.stdout:
            if first_token_time is None:
                first_token_time = time.time()

            if "error" in line.lower() or "exception" in line.lower():
                result["errors"].append(line.strip())

        proc.wait(timeout=timeout)

        end_time = time.time()

        result["total_ms"] = (end_time - start_time) * 1000
        result["prompt_ms"] = result["total_ms"]  # Simplified
        result["peak_vram_mb"] = peak_vram

        # OOM detection
        if proc.returncode in (137, 139, -9):
            result["oom"] = True
            result["errors"].append(f"Process killed (OOM or signal {proc.returncode})")

    except subprocess.TimeoutExpired:
        result["timeout"] = True
        result["errors"].append(f"Benchmark timed out after {timeout}s")
        try:
            proc.kill()
        except Exception:
            pass

    if first_token_time:
        result["ttft_ms"] = (first_token_time - start_time) * 1000

    # If we couldn't measure properly, set defaults
    if result["total_ms"] == 0:
        result["total_ms"] = timeout * 1000

    return result


def _recover_oom(cmd: list[str], max_retries: int = 3) -> dict:
    """Try running with reduced memory settings after OOM."""
    for retry in range(max_retries):
        # Reduce context window and batch size
        new_cmd = list(cmd)
        new_cmd.extend(["-c", str(1024 * (3 - retry))])
        new_cmd.extend(["-b", str(32 * (3 - retry))])
        new_cmd.extend(["-ngl", str(max(0, int(new_cmd.index("--gpu-layers")) + 1) - 5)])

        result = _run_benchmark(new_cmd)
        if not result["oom"]:
            result["oom_recovered"] = True
            return result

    return {"oom_recovered": False, "timeout": False, "errors": ["OOM recovery failed after 3 retries"]}


def run_sweep(config: SweepConfig, system: Optional[SystemInfo] = None) -> list[SweepResult]:
    """Run the full parameter sweep."""
    if system is None:
        system = detect_system()

    results = []

    if config.dry_run or config.skip_runs:
        # Just generate configs
        configs = _generate_sweep_params(config.backend, ModelProbe(), system)
        for params in configs:
            result = SweepResult(
                config_hash=_make_config_hash(config.backend, params),
                backend=config.backend,
                model_path=config.model_path,
                params=params,
            )
            results.append(result)
        return results

    # Get backend probe
    from .probe import probe_llama_cpp, probe_mlx, probe_vllm
    probers = {"llama.cpp": probe_llama_cpp, "mlx": probe_mlx, "vllm": probe_vllm}
    backend_probe = probers.get(config.backend, probe_llama_cpp)()

    if not backend_probe.available:
        return [SweepResult(
            errors=[f"Backend {config.backend} is not available"]
        )]

    # Generate actual sweep configs
    sweep_configs = _generate_sweep_params(config.backend, ModelProbe(), system)

    for params in sweep_configs:
        # Build command
        cmd = _build_llama_cmd(config.model_path, backend_probe, params)

        # Check if model exists
        if not os.path.exists(config.model_path):
            results.append(SweepResult(
                config_hash=_make_config_hash(config.backend, params),
                backend=config.backend,
                model_path=config.model_path,
                params=params,
                errors=[f"Model not found: {config.model_path}"],
            ))
            continue

        result = SweepResult(
            config_hash=_make_config_hash(config.backend, params),
            backend=config.backend,
            model_path=config.model_path,
            params=params,
        )

        # Warmup runs
        for _ in range(config.warmup_runs):
            _run_benchmark(cmd, timeout=30)

        # Measurement runs
        metrics = {"ttft_ms": [], "total_ms": [], "tokens": []}
        oom_count = 0

        for run in range(config.measurement_runs):
            run_result = _run_benchmark(cmd, timeout=config.timeout_per_run)

            if run_result["oom"]:
                oom_count += 1
                # Try OOM recovery
                recovered = _recover_oom(cmd)
                if recovered.get("oom_recovered"):
                    result.oom_recovered = True
                    metrics["ttft_ms"].append(recovered.get("ttft_ms", 0))
                else:
                    result.errors.append(f"OOM on run {run + 1}")
                continue

            if run_result["timeout"]:
                result.timeout_recovered = True
                metrics["ttft_ms"].append(config.timeout_per_run * 1000)
                continue

            metrics["ttft_ms"].append(run_result["ttft_ms"])
            metrics["total_ms"].append(run_result["total_ms"])
            metrics["tokens"].append(run_result.get("tokens", 1))

        # Average metrics
        if metrics["ttft_ms"]:
            result.ttft_ms = sum(metrics["ttft_ms"]) / len(metrics["ttft_ms"])
        if metrics["total_ms"]:
            result.tokens_per_second = 1.0 / (sum(metrics["total_ms"]) / len(metrics["total_ms"]) / 1000) if metrics["total_ms"] else 0
        if metrics["tokens"]:
            result.tokens_per_second = sum(metrics["tokens"]) / len(metrics["tokens"])

        result.errors = list(set(results[-1].errors) if results else [])

        results.append(result)

    return results


def run_sweep_json(config: SweepConfig, system=None):
    """Run sweep and return results as JSON."""
    if system is None:
        system = detect_system()
    results = run_sweep(config, system)
    return json.dumps([asdict(r) for r in results], indent=2, default=str)


if __name__ == "__main__":
    import sys
    config = SweepConfig(
        backend=sys.argv[1] if len(sys.argv) > 1 else "llama.cpp",
        model_path=sys.argv[2] if len(sys.argv) > 2 else "~/.cache/huggingface/hub/model.gguf",
        dry_run=True,
        skip_runs=True,
        params=[],
    )
    print(run_sweep_json(config))

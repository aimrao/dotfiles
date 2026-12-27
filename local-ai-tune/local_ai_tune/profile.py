"""Generate per-model optimization profiles."""

import json
from pathlib import Path
from typing import Optional

from .detect import detect_system, GPUInfo
from .probe import probe_model, ModelProbe
from .sweep import SweepConfig
from .score import score_all


def _get_system_dict(system: Optional[object]) -> dict:
    """Convert system dataclass to dict if needed."""
    if system is None:
        return {}
    if isinstance(system, dict):
        return system
    from dataclasses import asdict
    return asdict(system)


def generate_model_profile(model_path: str, system: Optional[object] = None,
                           results_file: Optional[str] = None) -> dict:
    """Generate an optimization profile for a single model."""
    system_dict = _get_system_dict(system)

    model_probe = probe_model(model_path, system)
    profile = {
        "model_path": model_path,
        "format": model_probe.format,
        "size_mb": model_probe.size_mb,
        "params": model_probe.params,
        "architecture": model_probe.arch,
        "supported_backends": model_probe.supported_backends,
        "hardware_fit": {},
        "recommendations": {},
        "notes": model_probe.notes,
    }

    gpu = system_dict.get("gpu", {})
    ram_total = system_dict.get("ram_total", 0)
    vram_total = gpu.get("vram_total", 0) if isinstance(gpu, dict) else 0
    threads = system_dict.get("cpu_threads", 1)

    # Hardware fit analysis
    fit = {
        "vram_sufficient": vram_total > 0 and model_probe.size_mb < vram_total * 0.9,
        "ram_sufficient": ram_total > model_probe.size_mb * 1.2,
        "cpu_adequate": threads >= 4,
        "best_format": model_probe.format,
    }

    if model_probe.format == "GGUF" and vram_total > 0:
        # Estimate GPU layers needed
        ng_layers = min(999, int(vram_total / (model_probe.size_mb / 100)))
        fit["vram_utilization"] = round(model_probe.size_mb / vram_total * 100, 1) if vram_total else 0
        fit["recommended_gpu_layers"] = ng_layers
        fit["recommended_ctx"] = min(131072, int(ram_total / 4))
        fit["recommended_threads"] = min(threads, 64)
        fit["recommended_batch"] = 2048
        fit["recommended_ubatch"] = 128
        fit["kv_quant"] = "f16" if vram_total < 24576 else "f32"  # 24GB threshold
        fit["flash_attn"] = True

    if model_probe.arch == "moe":
        fit["moE_optimized"] = True
        fit["recommended_ngl"] = max(10, fit.get("recommended_gpu_layers", 0) // 2)
        fit["notes"] = ["MoE model: reduce GPU layers, increase CPU offload"]

    profile["hardware_fit"] = fit

    # Backend recommendations
    recs = {}
    if "llama.cpp" in model_probe.supported_backends:
        recs["llama.cpp"] = {
            "priority": 1,
            "flags": [
                f"-ngl {fit.get('recommended_gpu_layers', 0)}",
                f"-c {fit.get('recommended_ctx', 8192)}",
                f"-t {fit.get('recommended_threads', threads)}",
                f"-b {fit.get('recommended_batch', 2048)}",
                f"-ub {fit.get('recommended_ubatch', 128)}",
                f"--kv-{fit.get('kv_quant', 'f16')}",
                "--flash-attn",
                "--no-mmap",  # Disable hidden speed hacks for fair benchmark
            ],
            "use_case": "General purpose, best compatibility",
        }
    if "vllm" in model_probe.supported_backends:
        recs["vllm"] = {
            "priority": 2,
            "flags": [
                f"--max-model-len {fit.get('recommended_ctx', 8192)}",
                f"--quantization fp16",
            ],
            "use_case": "High-throughput serving, multi-GPU",
        }
    if "mlx" in model_probe.supported_backends:
        recs["mlx"] = {
            "priority": 3,
            "flags": [
                f"--max-tokens 2048",
                f"--quantize {fit.get('kv_quant', 'q4')}",
            ],
            "use_case": "Apple Silicon optimized",
        }

    profile["recommendations"] = recs

    return profile


def generate_all_profiles(system: Optional[object] = None, results_file: Optional[str] = None,
                          output_path: str = "generated/profiles.json") -> dict:
    """Generate profiles for all detected models."""
    if system is None:
        system = detect_system()

    # Handle both dict and SystemInfo dataclass
    if hasattr(system, "model_files"):
        models = system.model_files
    else:
        models = system.get("model_files", []) if isinstance(system, dict) else []
    model_paths = [m["path"] for m in models if isinstance(m, dict) and m.get("path") and Path(m["path"]).exists()]

    profiles = {}
    for path in model_paths:
        profile = generate_model_profile(path, system)
        profiles[path] = profile

    # Convert system dataclass to dict for JSON serialization
    from dataclasses import asdict
    if hasattr(system, "__dict__") and not isinstance(system, dict):
        system_dict = asdict(system)
    else:
        system_dict = system

    result = {
        "system": system_dict,
        "models": profiles,
        "count": len(profiles),
    }

    # Write output
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w') as f:
        json.dump(result, f, indent=2, default=str)

    result["output_path"] = output_path
    return result


if __name__ == "__main__":
    import sys
    output = sys.argv[1] if len(sys.argv) > 1 else "generated/profiles.json"
    result = generate_all_profiles(output_path=output)
    print(f"Generated {result['count']} profiles → {result['output_path']}")

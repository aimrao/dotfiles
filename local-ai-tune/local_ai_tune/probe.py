"""Backend probing: llama.cpp, MLX, ExLlamaV3, vLLM, SGLang, Strata, Basalt."""

import json
import os
import re
import subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional

from .detect import SystemInfo, detect_system


@dataclass
class BackendProbe:
    name: str = ""
    version: str = ""
    available: bool = False
    path: str = ""
    supports_speculative_decoding: bool = False
    supports_mtp: bool = False  # Mirostat Targeted / Multi-Token Prediction
    supports_kv_quant: bool = False
    supports_flash_attn: bool = False
    max_context: int = 0
    max_batch: int = 0
    model_formats: list[str] = field(default_factory=list)
    tool_template: str = ""  # Supported chat/tool template
    flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class ModelProbe:
    model_path: str = ""
    format: str = ""
    size_mb: float = 0
    params: str = ""  # e.g. "35B", "3B"
    arch: str = ""  # dense, moe, etc.
    supported_backends: list[str] = field(default_factory=list)
    backend_flags: dict[str, list[str]] = field(default_factory=dict)
    recommended_ngl: int = 0
    recommended_ctx: int = 0
    recommended_threads: int = 0
    notes: list[str] = field(default_factory=list)


def _probe_available(cmd: list[str]) -> tuple[bool, str, str]:
    """Check if a command is available and get its version."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        version_output = (result.stdout + result.stderr).strip()
        return result.returncode == 0, version_output[:500] if version_output else ""
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return False, ""


def _probe_cmd_exists(cmd_name: str) -> bool:
    """Check if a binary exists in PATH."""
    try:
        subprocess.run(["which", cmd_name], capture_output=True, text=True, timeout=5)
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return False


def probe_llama_cpp() -> BackendProbe:
    """Probe llama.cpp backend."""
    bp = BackendProbe(name="llama.cpp")

    if _probe_cmd_exists("llama-server") or _probe_cmd_exists("llama-cli") or _probe_cmd_exists("llama-bind-cli"):
        bp.available = True
        bp.path = "llama-server"

        # Try to get version
        for cmd in [["llama-server", "--version"], ["llama-cli", "--version"], ["llama-server", "-h"]]:
            ok, ver = _probe_available(cmd)
            if ok and ver:
                bp.version = ver[:200]
                bp.flags.append("--help")
                break

        bp.supports_speculative_decoding = True
        bp.supports_mtp = False  # No native MTP in llama.cpp
        bp.supports_kv_quant = True
        bp.supports_flash_attn = True  # llama.cpp has fa support
        bp.max_context = 131072
        bp.max_batch = 4096
        bp.model_formats = ["gguf", "ggml"]
        bp.tool_template = "llama.cpp chat template (alpaca/vicuna/custom)"
        bp.flags = [
            "-ngl", "--gpu-layers",
            "-c", "--ctx-size",
            "-t", "--threads",
            "-tb", "--threads-batch",
            "-b", "--batch-size",
            "-ub", "--ubatch-size",
            "--flash-attn",
            "--kv-f32", "--kv-f16", "--kv-i8", "--kv-i4",  # KV quantization
            "--mlock", "--no-mmap",
            "-fa", "--flash-attn",
            "--speculative", "--model-draft",  # Speculative decoding
        ]
        bp.notes = [
            "Baseline backend - disable hidden speed hacks (--no-mmap, --mlock off for fair testing)",
            "Supports -ngl (GPU layers), -c (context), -t (threads), -fa (flash attention)",
            "KV cache quantization: --kv-f32 (default), --kv-f16, --kv-i8, --kv-i4",
            "Batch/ubatch: -b/--batch-size, -ub/--ubatch-size",
        ]

    return bp


def probe_mlx() -> BackendProbe:
    """Probe Apple MLX backend."""
    bp = BackendProbe(name="MLX")

    try:
        import mlx.llm  # noqa: F401
        bp.available = True
        bp.version = "mlx (python package)"
    except ImportError:
        # Check for mlx-lm CLI
        if _probe_cmd_exists("mlx-lm"):
            bp.available = True
            bp.path = "mlx-lm"
            ok, ver = _probe_available(["mlx-lm", "--version"])
            if ok:
                bp.version = ver[:200]

    if bp.available:
        bp.supports_speculative_decoding = False
        bp.supports_mtp = False
        bp.supports_kv_quant = True
        bp.supports_flash_attn = False
        bp.max_context = 4096
        bp.max_batch = 128
        bp.model_formats = ["gguf", "safetensors"]
        bp.tool_template = "chatml / alpaca"
        bp.flags = [
            "--model",
            "--max-tokens",
            "--prompt-templates",
            "--quantize",  # KV + weight quantization
            "--quantize-kv",  # KV-only quantization
            "--kv-bits",  # KV cache bits
        ]
        bp.notes = [
            "Apple Silicon only",
            "Uses MLX framework with efficient tensor operations",
            "Supports weight and KV cache quantization",
        ]

    return bp


def probe_exllamav3() -> BackendProbe:
    """Probe ExLlamaV3 backend."""
    bp = BackendProbe(name="ExLlamaV3")

    try:
        import exllamav3  # noqa: F401
        bp.available = True
        bp.version = "exllamav3 (python package)"
    except ImportError:
        bp.notes.append("Package not installed: pip install exllamav3")

    if bp.available:
        bp.supports_speculative_decoding = True
        bp.supports_mtp = False
        bp.supports_kv_quant = True
        bp.supports_flash_attn = True
        bp.max_context = 131072
        bp.max_batch = 64
        bp.model_formats = ["exl4", "exb"]
        bp.tool_template = "chatml / llama3 / custom"
        bp.flags = [
            "--model",
            "--max-length",
            "--max-batch-size",
            "--quant-mode",
            "--speculative",
            "--draft-scale",
        ]
        bp.notes = [
            "CUDA only, highly optimized",
            "Supports speculative decoding",
            "EXL4 quantized models",
        ]

    return bp


def probe_vllm() -> BackendProbe:
    """Probe vLLM backend."""
    bp = BackendProbe(name="vLLM")

    try:
        import vllm  # noqa: F401
        bp.available = True
        bp.version = "vllm (python package)"
    except ImportError:
        if _probe_cmd_exists("vllm"):
            bp.available = True
            bp.path = "vllm"

    if bp.available:
        bp.supports_speculative_decoding = True
        bp.supports_mtp = True  # vLLM supports speculative decoding variants
        bp.supports_kv_quant = True
        bp.supports_flash_attn = True
        bp.max_context = 131072
        bp.max_batch = 4096
        bp.model_formats = ["safetensors", "pt"]
        bp.tool_template = "chatml / chat-template (HuggingFace)"
        bp.flags = [
            "--model",
            "--max-model-len",
            "--tensor-parallel-size",
            "--quantization",
            "--speculative-model",
            "--num-speculative-tokens",
            "--enforce-eager",
            "--disable-log-requests",
        ]
        bp.notes = [
            "High-throughput serving engine",
            "Supports PagedAttention and speculative decoding",
            "Multi-GPU support via tensor parallelism",
        ]

    return bp


def probe_sglang() -> BackendProbe:
    """Probe SGLang backend."""
    bp = BackendProbe(name="SGLang")

    try:
        import sglang  # noqa: F401
        bp.available = True
        bp.version = "sglang (python package)"
    except ImportError:
        if _probe_cmd_exists("sglang"):
            bp.available = True
            bp.path = "sglang"

    if bp.available:
        bp.supports_speculative_decoding = True
        bp.supports_mtp = True
        bp.supports_kv_quant = True
        bp.supports_flash_attn = True
        bp.max_context = 131072
        bp.max_batch = 4096
        bp.model_formats = ["safetensors", "pt", "gguf"]
        bp.tool_template = "chatml / custom"
        bp.flags = [
            "--model-path",
            "--context-length",
            "--tensor-parallel-size",
            "--quantization",
            "--speculative-algorithm",
            "--speculative-num-stages",
        ]
        bp.notes = [
            "Structured output focused LLM serving framework",
            "Supports tree-based speculative decoding",
            "Radix cache for prefix matching",
        ]

    return bp


def probe_strata() -> BackendProbe:
    """Probe Strata backend (if available)."""
    bp = BackendProbe(name="Strata")

    if _probe_cmd_exists("strata") or _probe_cmd_exists("strata-server"):
        bp.available = True
        bp.path = "strata"
        ok, ver = _probe_available(["strata", "--version"])
        if ok:
            bp.version = ver[:200]
        bp.notes.append("Strata backend detected")
    else:
        bp.notes.append("Not found in PATH")

    bp.supports_speculative_decoding = False
    bp.supports_mtp = False
    bp.supports_kv_quant = False
    bp.supports_flash_attn = False
    bp.max_context = 8192
    bp.model_formats = ["gguf"]
    bp.tool_template = ""
    bp.flags = ["--help"]

    return bp


def probe_basalt() -> BackendProbe:
    """Probe Basalt backend (if available)."""
    bp = BackendProbe(name="Basalt")

    if _probe_cmd_exists("basalt") or _probe_cmd_exists("basalt-server"):
        bp.available = True
        bp.path = "basalt"
        ok, ver = _probe_available(["basalt", "--version"])
        if ok:
            bp.version = ver[:200]
        bp.notes.append("Basalt backend detected")
    else:
        bp.notes.append("Not found in PATH")

    bp.supports_speculative_decoding = False
    bp.supports_mtp = False
    bp.supports_kv_quant = False
    bp.supports_flash_attn = False
    bp.max_context = 8192
    bp.model_formats = ["gguf"]
    bp.tool_template = ""
    bp.flags = ["--help"]

    return bp


def probe_model(model_path: str, system: Optional[SystemInfo] = None) -> ModelProbe:
    """Probe a specific model file for backend compatibility."""
    mp = ModelProbe(model_path=model_path)

    path = Path(model_path)
    if not path.exists():
        mp.notes.append(f"Model file not found: {model_path}")
        return mp

    mp.size_mb = round(path.stat().st_size / (1024 * 1024), 1)
    ext = path.suffix.lower().lstrip('.')

    # Determine format
    if ext in ('gguf', 'ggml'):
        mp.format = "GGUF"
    elif ext == 'safetensors':
        mp.format = "Safetensors"
    elif ext in ('pt', 'pth'):
        mp.format = "PyTorch"
    elif ext == 'mlx':
        mp.format = "MLX"
    else:
        mp.format = ext

    # Determine model size class from filename
    name_lower = path.name.lower()
    size_match = None
    for pattern in (r'(\d+(?:\.\d+)?)\s*[bB]i?l', r'(\d+(?:\.\d+)?)\s*[mM]i?l', r'(\d+)b'):
        m = None
        for match in re.finditer(pattern, name_lower):
            m = match
        if m:
            size_match = m
            break

    if size_match:
        params_str = size_match.group(1)
        mp.params = f"{params_str}B" if 'B' not in params_str and 'm' not in params_str.lower() else params_str
        params_val = float(params_str)
        if params_val < 1:
            mp.params = f"{params_val}B"
        elif params_val >= 100:
            mp.params = f"{params_val}B"
        else:
            mp.params = f"{params_val}B"

    # Determine architecture type
    if 'moe' in name_lower or 'moe' in path.parent.name.lower():
        mp.arch = "moe"
    elif any(kw in name_lower for kw in ('dense', 'base', 'instruct', 'chat', 'bonus', 'awq', 'gptq')):
        mp.arch = "dense"
    else:
        mp.arch = "unknown"

    # Determine supported backends
    if mp.format == "GGUF":
        mp.supported_backends = ["llama.cpp", "strata", "basalt"]
        try:
            import mlx.llm  # noqa: F401
            mp.supported_backends.append("mlx")
        except ImportError:
            pass
    elif mp.format == "Safetensors":
        mp.supported_backends = ["vllm", "sglang", "exllamav3", "mlx"]
    elif mp.format == "PyTorch":
        mp.supported_backends = ["vllm", "sglang", "exllamav3", "mlx"]

    # Calculate recommended parameters based on hardware
    if system:
        gpu = system.gpu
        ram = system.ram_total  # MB

        if gpu.vram_total > 0:
            mp.recommended_ngl = min(999, int(gpu.vram_total / 10))  # Rough estimate
            if mp.arch == "moe":
                mp.recommended_ngl = max(10, mp.recommended_ngl // 2)  # MoE needs less GPU layers
        else:
            mp.recommended_ngl = 0  # CPU only

        mp.recommended_ctx = min(131072, ram // 4)  # 25% of RAM for context
        mp.recommended_threads = max(1, min(system.cpu_threads, 64))

        if mp.size_mb > ram * 0.8:
            mp.notes.append(f"Model ({mp.size_mb}MB) is >80% of RAM ({ram}MB); use quantized variant")

    return mp


def probe_all(backends: Optional[list[str]] = None,
              models: Optional[list[str]] = None,
              system: Optional[SystemInfo] = None) -> dict:
    """Probe all requested backends and models."""
    results = {}

    backend_probers = {
        "llama.cpp": probe_llama_cpp,
        "mlx": probe_mlx,
        "exllamav3": probe_exllamav3,
        "vllm": probe_vllm,
        "sglang": probe_sglang,
        "strata": probe_strata,
        "basalt": probe_basalt,
    }

    if backends is None:
        backends = list(backend_probers.keys())

    for name in backends:
        if name in backend_probers:
            results[name] = asdict(backend_probers[name]())

    if models:
        results["models"] = []
        for model_path in models:
            mp = probe_model(model_path, system)
            results["models"].append(asdict(mp))
    elif system:
        # Probe detected model files
        for mf in system.model_files:
            if mf.get("path"):
                mp = probe_model(mf["path"], system)
                results["models"].append(asdict(mp))

    return results


def probe_all_json(backends=None, models=None, system=None):
    """Return probe results as JSON string."""
    return json.dumps(probe_all(backends, models, system), indent=2)


if __name__ == "__main__":
    import sys
    import re
    system = detect_system()
    args = sys.argv[1:]
    b_list = [a for a in args if a.startswith("--backends=")]
    b_names = b_list[0].split("=")[1].split(",") if b_list else ["llama.cpp"]
    print(probe_all_json(backends=b_names, system=system))

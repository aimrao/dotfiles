"""Hardware, OS, and model file detection."""

import json
import os
import platform
import re
import subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional


@dataclass
class GPUInfo:
    vendor: str = ""
    model: str = ""
    vram_total: int = 0  # MB
    vram_free: int = 0   # MB
    unified_memory: bool = False
    unified_size: int = 0  # MB
    cuda_version: str = ""
    compute_capability: str = ""
    driver_version: str = ""
    # For AMD
    amdgpu: bool = False
    # For Apple Silicon
    apple_silicon: bool = False
    apple_chip: str = ""


@dataclass
class SystemInfo:
    os_name: str = ""
    os_release: str = ""
    kernel: str = ""
    arch: str = ""
    cpu_model: str = ""
    cpu_cores: int = 0
    cpu_threads: int = 0
    ram_total: int = 0  # MB
    ram_available: int = 0  # MB
    swap_total: int = 0  # MB
    gpu: GPUInfo = field(default_factory=GPUInfo)
    model_files: list[dict] = field(default_factory=list)
    model_dirs_scanned: list[str] = field(default_factory=list)


def _run(cmd: list[str], timeout: int = 10) -> Optional[str]:
    """Run a command and return stdout, or None on failure."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        output = result.stdout.strip()
        return output if output else None
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None


def _parse_mb(value_str: str) -> int:
    """Extract megabytes from a string like '8192 MiB' or '16 GB'."""
    if not value_str:
        return 0
    match = re.search(r'([\d.]+)\s*(?:GiB|GB|MiB|MB)', value_str)
    if match:
        val = float(match.group(1))
        if match.group(2) in ('GiB', 'GB'):
            return int(val * 1024)
        return int(val)
    # Try raw number (assume MB)
    match = re.search(r'([\d.]+)', value_str)
    return int(float(match.group(1))) if match else 0


def detect_gpu() -> GPUInfo:
    """Detect GPU information."""
    gpu = GPUInfo()

    # --- NVIDIA ---
    nvidia_smi = _run(["nvidia-smi", "--query-gpu=name,driver_version,cuda_version_id,memory.total,memory.free,compute_cap",
                        "--format=csv,noheader,nounits"])
    if nvidia_smi:
        gpu.vendor = "NVIDIA"
        lines = nvidia_smi.split('\n')
        if lines:
            parts = [p.strip() for p in lines[0].split(',')]
            if len(parts) >= 4:
                gpu.model = parts[0]
                gpu.driver_version = parts[1]
                cuda_ver = parts[2]
                if cuda_ver:
                    gpu.cuda_version = f"{int(cuda_ver) // 1000}.{int(cuda_ver) % 1000}"
                gpu.vram_total = _parse_mb(parts[3]) if parts[3] else 0
                gpu.vram_free = _parse_mb(parts[4]) if len(parts) > 4 else 0
                if len(parts) > 5 and parts[5]:
                    gpu.compute_capability = parts[5].replace('.', '')
        # Try again with a different format for reliability
        if not gpu.vram_total:
            vram = _run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader"])
            if vram:
                gpu.vram_total = _parse_mb(vram.split('\n')[0])
        return gpu

    # --- Apple Silicon ---
    if platform.system() == "Darwin" or os.environ.get("APPLE_SILICON"):
        chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        if not chip:
            # Try the newer way on Apple Silicon
            hardware = _run(["system_profiler", "SPHardwareDataType"])
            if hardware and "Apple" in hardware:
                gpu.apple_silicon = True
                gpu.unified_memory = True
                # Extract chip name
                if "M" in hardware:
                    match = re.search(r'(M\d+(?:\s*(?:Pro|Max))?)(\d)?', hardware)
                    if match:
                        gpu.apple_chip = match.group(1)
                # Extract unified memory
                mem_match = re.search(r'(\d+)\s*GB', hardware)
                if mem_match:
                    gpu.unified_size = int(mem_match.group(1)) * 1024
                    gpu.vram_total = gpu.unified_size
                gpu.vendor = "Apple"
                return gpu

        # Check if Apple MLX is available
        try:
            import mlx.core  # noqa: F401
            gpu.apple_silicon = True
            gpu.unified_memory = True
            gpu.vendor = "Apple"
            gpu.apple_chip = _run(["uname", "-m"]) or "arm64"
        except ImportError:
            pass

    # --- AMD (Linux) ---
    rocm_smi = _run(["rocm-smi", "--showmeminfo", "vram"])
    if rocm_smi:
        gpu.vendor = "AMD"
        gpu.amdgpu = True
        gpu.model = "AMD GPU (Radeon)"
        for line in rocm_smi.split('\n'):
            vram_match = re.search(r'(\d+)\s+MB', line)
            if vram_match:
                gpu.vram_total = int(vram_match.group(1))
                break

    # AMD fallback: /sys/class/drm/card*/device/resource
    if not gpu.vram_total and gpu.vendor == "AMD":
        for card in sorted(Path("/sys/class/drm").glob("card[0-9]*/device/resource")):
            if card.exists():
                try:
                    res = card.read_text().strip()
                    # Format: "0x<start>-0x<end> 0x<flags>"
                    addr_range = res.split()[0]
                    start, end = addr_range.split('-')
                    start_int = int(start, 16)
                    end_int = int(end, 16)
                    size_bytes = end_int - start_int + 1
                    gpu.vram_total = size_bytes // (1024 * 1024)
                except (ValueError, IndexError):
                    pass
                if gpu.vram_total > 0:
                    break

    # AMD fallback: lspci -v
    if not gpu.vram_total and gpu.vendor == "AMD":
        lspci_v = _run(["lspci", "-v", "-s", "01:00.0", "-v"])
        if lspci_v:
            for line in lspci_v.split('\n'):
                if 'Memory at' in line and '[' in line:
                    # e.g. "Memory at e0000000 (64-bit, non-prefetchable) [size=16M]"
                    size_match = re.search(r'\[size=(\d+)([KMG]?)\]', line)
                    if size_match:
                        size_val = int(size_match.group(1))
                        suffix = size_match.group(2)
                        if suffix == 'G':
                            gpu.vram_total = size_val * 1024
                        elif suffix == 'M':
                            gpu.vram_total = size_val
                        else:
                            gpu.vram_total = size_val // (1024 * 1024)
                        gpu.model = re.search(r'(.+?)\s+VGA', line)
                        break

    # --- Fallback: check /sys/class/drm ---
    if not gpu.vendor:
        drm_cards = Path("/sys/class/drm")
        if drm_cards.exists():
            for card in sorted(drm_cards.glob("card[0-9]*/device")):
                if card.exists():
                    vendor_file = card / "vendor"
                    if vendor_file.exists():
                        vendor_id = vendor_file.read_text().strip()
                        if vendor_id == "0x10de":
                            gpu.vendor = "NVIDIA"
                        elif vendor_id in ("0x1002", "0x1022"):
                            gpu.vendor = "AMD"

    # --- Fallback: lshw / lspci ---
    if not gpu.vendor:
        lspci = _run(["lspci"])
        if lspci:
            for line in lspci.split('\n'):
                if "vga" in line.lower() or "3d" in line.lower():
                    gpu.model = line.split(':')[2].strip() if len(line.split(':')) > 2 else line
                    if "nvidia" in line.lower():
                        gpu.vendor = "NVIDIA"
                    elif "amd" in line.lower() or "radeon" in line.lower():
                        gpu.vendor = "AMD"
                    elif "intel" in line.lower():
                        gpu.vendor = "Intel"
                    break

    return gpu


def detect_system() -> SystemInfo:
    """Detect system hardware information."""
    info = SystemInfo()

    # OS info
    info.os_name = platform.system()
    info.os_release = platform.release()
    info.kernel = platform.release()
    info.arch = platform.machine()

    # CPU
    info.cpu_model = _run(["lscpu", "-p", "model"]) or _run(["cat", "/proc/cpuinfo"]) or ""
    cpu_info_raw = _run(["lscpu"])
    if cpu_info_raw:
        for line in cpu_info_raw.split('\n'):
            if 'CPU(s):' in line and 'Thread' not in line:
                val = line.split(':')[1].strip()
                # Handle ranges like "0-15" → 16
                if '-' in val:
                    parts = val.split('-')
                    info.cpu_threads = int(parts[-1]) + 1 - int(parts[0])
                else:
                    try:
                        info.cpu_threads = int(val)
                    except ValueError:
                        pass
            if 'Core(s) per socket:' in line:
                pass
            if 'Model name:' in line:
                info.cpu_model = line.split(':')[1].strip()
            if 'Socket(s):' in line:
                pass

    if not info.cpu_threads:
        info.cpu_threads = os.cpu_count() or 1

    # Calculate cores from threads / sockets
    if cpu_info_raw:
        sockets = 1
        for line in cpu_info_raw.split('\n'):
            if 'Socket(s):' in line:
                try:
                    sockets = int(line.split(':')[1].strip())
                except ValueError:
                    pass
        cores_per_socket = 1
        for line in cpu_info_raw.split('\n'):
            if 'Core(s) per socket:' in line:
                try:
                    cores_per_socket = int(line.split(':')[1].strip())
                except ValueError:
                    pass
        info.cpu_cores = sockets * cores_per_socket
        if info.cpu_cores == 0:
            info.cpu_cores = info.cpu_threads

    # RAM
    meminfo = _run(["cat", "/proc/meminfo"])
    if meminfo:
        for line in meminfo.split('\n'):
            if 'MemTotal:' in line:
                info.ram_total = int(line.split()[1])  # kB → MB
            elif 'MemAvailable:' in line:
                info.ram_available = int(line.split()[1])
            elif 'SwapTotal:' in line:
                info.swap_total = int(line.split()[1])

    # GPU
    info.gpu = detect_gpu()

    return info


def scan_model_dirs(dirs: Optional[list[str]] = None) -> list[dict]:
    """Scan directories for AI model files."""
    model_patterns = {
        "*.gguf": "GGUF",
        "*.bin": "Safetensors/CKPT",
        "*.pt": "PyTorch",
        "*.pth": "PyTorch",
        "*.safetensors": "Safetensors",
        "*.mlx": "MLX",
        "*.onnx": "ONNX",
        "*.ggml": "GGML (legacy)",
    }

    model_files = []
    scan_dirs = dirs or []

    # Add common model directories
    common_dirs = [
        Path.home() / ".cache" / "huggingface" / "hub",
        Path.home() / ".local" / "share" / "ollama" / "models",
        Path.home() / "models",
        Path.home() / ".cache" / "ollama" / "models",
        Path.cwd() / "models",
        Path("/opt") / "models",
    ]

    for d in scan_dirs:
        if d not in common_dirs:
            common_dirs.insert(0, Path(d))

    for model_dir in common_dirs:
        expanded = model_dir.expanduser()
        if not expanded.exists():
            continue

        model_files.append({
            "directory": str(expanded),
            "type": "dir",
        })

        for ext, fmt in model_patterns.items():
            for f in sorted(expanded.glob(f"**/{ext}")):
                stat = f.stat()
                model_files.append({
                    "path": str(f),
                    "format": fmt,
                    "size_bytes": stat.st_size,
                    "size_mb": round(stat.st_size / (1024 * 1024), 1),
                    "filename": f.name,
                    "directory": str(f.parent),
                })

    return model_files


def detect(model_dirs: Optional[list[str]] = None, deep: bool = False) -> dict:
    """Full hardware and model detection."""
    system = detect_system()
    system.model_files = scan_model_dirs(model_dirs)
    system.model_dirs_scanned = [mf["directory"] for mf in system.model_files if mf.get("type") == "dir"]

    return asdict(system)


def detect_json(model_dirs: Optional[list[str]] = None, deep: bool = False) -> str:
    """Return detection results as JSON string."""
    return json.dumps(detect(model_dirs, deep), indent=2)


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    deep = "--deep" in args
    json_out = "--json" in args
    dirs = [a for a in sys.argv[1:] if not a.startswith("-")]
    result = detect_json(dirs if dirs else None, deep)
    print(result)

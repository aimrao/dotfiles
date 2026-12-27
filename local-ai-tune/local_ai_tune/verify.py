"""Verify installation and rollback check."""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional


@dataclass
class CheckResult:
    name: str = ""
    passed: bool = True
    level: str = "info"  # info | warning | error
    message: str = ""
    fix: str = ""


@dataclass
class VerifyReport:
    checks: list[dict] = None
    passed: int = 0
    failed: int = 0
    warnings: int = 0
    total: int = 0
    backup_exists: bool = False
    backup_path: str = ""
    rollback_available: bool = False
    summary: str = ""


def verify_settings(settings_path: str = "generated/settings.json") -> CheckResult:
    """Verify settings.json exists and is valid."""
    result = CheckResult(name="settings.json")

    if not os.path.exists(settings_path):
        result.passed = False
        result.level = "error"
        result.message = f"Settings file not found: {settings_path}"
        result.fix = "Run: local-ai-tune guard --output $settings_path"
        return result

    try:
        with open(settings_path) as f:
            settings = json.load(f)

        # Verify required sections
        if "guardrails" not in settings:
            result.passed = False
            result.level = "warning"
            result.message = "Settings missing 'guardrails' section"
            result.fix = "Run: local-ai-tune guard"
            return result

        if "deny" not in settings.get("guardrails", {}):
            result.passed = False
            result.level = "warning"
            result.message = "Settings missing 'deny' rules"
            return result

        if "ask" not in settings.get("guardrails", {}):
            result.passed = False
            result.level = "warning"
            result.message = "Settings missing 'ask' rules"
            return result

    except json.JSONDecodeError as e:
        result.passed = False
        result.level = "error"
        result.message = f"Invalid JSON in settings: {e}"
        return result

    result.message = "Settings valid with deny/ask rules"
    return result


def verify_hook(hook_path: str = "generated/hook-pre_tool_use.sh") -> CheckResult:
    """Verify PreToolUse hook exists and is executable."""
    result = CheckResult(name="PreToolUse hook")

    if not os.path.exists(hook_path):
        result.passed = False
        result.level = "warning"
        result.message = f"Hook not found: {hook_path}"
        result.fix = "Run: local-ai-tune guard --hook-output $hook_path"
        return result

    if not os.access(hook_path, os.X_OK):
        result.passed = False
        result.level = "warning"
        result.message = f"Hook is not executable: {hook_path}"
        result.fix = f"Run: chmod +x {hook_path}"
        return result

    # Verify hook content
    with open(hook_path) as f:
        content = f.read()

    required_checks = ["BLOCK_PRIVILEGED_COMMANDS", "BLOCK_OUTSIDE_WORKSPACE",
                       "BLOCK_AUTH_OPS", "BLOCK_TRAVERSAL"]
    missing = [r for r in required_checks if r not in content]

    if missing:
        result.passed = False
        result.level = "warning"
        result.message = f"Hook missing checks: {', '.join(missing)}"
        result.fix = "Regenerate hook: local-ai-tune guard"
        return result

    result.message = "Hook valid with all required checks"
    return result


def verify_backend_available(backend: str = "llama.cpp") -> CheckResult:
    """Verify a backend is available."""
    result = CheckResult(name=f"backend:{backend}")

    bin_map = {
        "llama.cpp": ["llama-server", "llama-cli"],
        "mlx": ["mlx-lm"],
        "vllm": ["vllm"],
        "sglang": ["sglang"],
        "exllamav3": None,  # Python package only
        "strata": ["strata"],
        "basalt": ["basalt"],
    }

    bins = bin_map.get(backend)
    if bins is None:
        # Try as Python package
        try:
            __import__(backend.replace("-", "_"))
            result.passed = True
            result.message = f"{backend} available as Python package"
            return result
        except ImportError:
            result.passed = False
            result.level = "error"
            result.message = f"{backend} not found (pip install required)"
            result.fix = f"Run: pip install {backend}"
            return result

    found = False
    for bin_name in bins:
        if shutil.which(bin_name):
            result.passed = True
            result.message = f"{backend} available ({bin_name} found)"
            found = True
            break

    if not found:
        result.passed = False
        result.level = "error"
        result.message = f"{backend} not found in PATH"
        result.fix = f"Install {backend} and ensure it's in PATH"

    return result


def _sys_to_dict(system: Optional[object]) -> dict:
    """Convert system to dict."""
    if system is None:
        return {}
    if isinstance(system, dict):
        return system
    from dataclasses import asdict
    return asdict(system)


def verify_hardware(system: Optional[object] = None) -> CheckResult:
    """Verify hardware requirements."""
    result = CheckResult(name="hardware")

    if system is None:
        from .detect import detect_system
        system = detect_system()

    sd = _sys_to_dict(system)
    gpu = sd.get("gpu", {})
    vram = gpu.get("vram_total", 0) if isinstance(gpu, dict) else 0
    ram = sd.get("ram_total", 0)
    threads = sd.get("cpu_threads", 1)

    checks = []

    if vram == 0:
        result.level = "warning"
        result.message = "No GPU detected — running in CPU-only mode (slow)"
        result.fix = "Install GPU drivers and ensure nvidia-smi works"
    else:
        result.message = f"GPU detected: {vram}MB VRAM, {ram}MB RAM, {threads} threads"

    return result


def verify_backup(backup_path: str = "generated/.backup") -> tuple[bool, str]:
    """Check if backup exists and rollback is available."""
    if os.path.exists(backup_path):
        return True, backup_path
    return False, ""


def create_backup(source_dir: str, backup_path: str = "generated/.backup") -> str:
    """Create a backup of current settings."""
    src = Path(source_dir)
    bak = Path(backup_path)

    if not src.exists():
        return ""

    bak.mkdir(parents=True, exist_ok=True)

    # Backup settings and hooks
    for f in src.glob("*.json"):
        shutil.copy2(f, bak / f.name)
    for f in src.glob("*.sh"):
        shutil.copy2(f, bak / f.name)

    return str(bak)


def run_verify(settings_path: str = "generated/settings.json",
               hook_path: str = "generated/hook-pre_tool_use.sh",
               backend: str = "llama.cpp",
               backup_path: str = "generated/.backup",
               system: Optional[dict] = None) -> dict:
    """Run full verification."""
    checks = []

    # Run all checks
    checks.append(asdict(verify_settings(settings_path)))
    checks.append(asdict(verify_hook(hook_path)))
    checks.append(asdict(verify_backend_available(backend)))
    checks.append(asdict(verify_hardware(system)))

    # Backup check
    backup_exists, backup_location = verify_backup(backup_path)
    rollback_available = backup_exists

    # Count results
    passed = sum(1 for c in checks if c.get("passed"))
    failed = sum(1 for c in checks if not c.get("passed") and c.get("level") == "error")
    warnings = sum(1 for c in checks if not c.get("passed") and c.get("level") == "warning")

    # Summary
    summary_parts = []
    if passed:
        summary_parts.append(f"{passed} checks passed")
    if warnings:
        summary_parts.append(f"{warnings} warnings")
    if failed:
        summary_parts.append(f"{failed} failures")

    report = VerifyReport(
        checks=checks,
        passed=passed,
        failed=failed,
        warnings=warnings,
        total=len(checks),
        backup_exists=backup_exists,
        backup_path=backup_location,
        rollback_available=rollback_available,
        summary=" | ".join(summary_parts) if summary_parts else "No checks",
    )

    return asdict(report)


def verify_json(**kwargs):
    """Return verification report as JSON string."""
    return json.dumps(run_verify(**kwargs), indent=2, default=str)


if __name__ == "__main__":
    import sys
    print(verify_json())

#!/usr/bin/python3
"""Detect and optionally restore unintended Claude-Mem provider drift."""
from datetime import datetime, timezone
import json
import os
import sys
import tempfile
from pathlib import Path

home = Path.home()
state_dir = home / ".local/state/claude-mem-vault"
settings_path = home / ".claude-mem/settings.json"
keyfile = state_dir / "inference.key"
policy_path = state_dir / "provider-policy.json"
log_path = state_dir / "guard.log"

DEFAULT_POLICY = {
    "mode": "enforce_local",
    "provider": "openai-compatible",
    "base_url": "http://127.0.0.1:8082/v1",
    "model": "Qwen3.5-2B-Q5_K_M",
    "max_concurrent_agents": "1",
    "observation_batch_size": "6",
    "observer_context_window": "8192",
    "observer_max_output_tokens": "1024",
    "llm_timeout_ms": "300000",
    "llm_stream_idle_timeout_ms": "300000",
}


def load_policy() -> dict:
    if not policy_path.exists():
        return dict(DEFAULT_POLICY)
    data = json.loads(policy_path.read_text())
    return {**DEFAULT_POLICY, **data}


def init_policy() -> None:
    os.umask(0o077)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not policy_path.exists():
        policy_path.write_text(json.dumps(DEFAULT_POLICY, indent=2) + "\n")
        policy_path.chmod(0o600)


def expected_settings(policy: dict) -> dict:
    token = keyfile.read_text().strip() if keyfile.exists() else ""
    if not token:
        raise SystemExit("Empty or missing local inference key: " + str(keyfile))
    return {
        "CLAUDE_MEM_PROVIDER": policy["provider"],
        "CLAUDE_MEM_PROVIDER_BY_SOURCE": "",
        "CLAUDE_MEM_QUOTA_FALLBACK_PROVIDER": "",
        "CLAUDE_MEM_OPENAI_COMPAT_BASE_URL": policy["base_url"],
        "CLAUDE_MEM_OPENAI_COMPAT_MODEL": policy["model"],
        "CLAUDE_MEM_OPENAI_COMPAT_API_KEY": token,
        "CLAUDE_MEM_OPENAI_COMPAT_API_KEYS": "",
        "CLAUDE_MEM_OPENAI_COMPAT_SESSION_ENDPOINTS": "",
        "CLAUDE_MEM_OPENAI_COMPAT_MODEL_FROM_SESSION": "false",
        "CLAUDE_MEM_OPENAI_COMPAT_MODEL_FROM_HOST": "false",
        "CLAUDE_MEM_OPENAI_COMPAT_PRIMARY_PROFILE": "",
        "CLAUDE_MEM_OPENAI_COMPAT_PRESET": "",
        "CLAUDE_MEM_OPENAI_COMPAT_FALLBACK_BASE_URL": "",
        "CLAUDE_MEM_OPENAI_COMPAT_FALLBACK_PROFILE": "",
        "CLAUDE_MEM_OPENAI_COMPAT_FALLBACK_MODELS": "",
        "CLAUDE_MEM_OPENAI_COMPAT_FALLBACK_MODEL": "",
        "CLAUDE_MEM_OPENAI_COMPAT_FALLBACK_PRESET": "",
        "CLAUDE_MEM_OPENAI_COMPAT_EXTRA_BODY": json.dumps(
            {"chat_template_kwargs": {"enable_thinking": False}, "temperature": 0}
        ),
        "CLAUDE_MEM_OPENAI_COMPAT_OBSERVATION_BATCH_SIZE": str(
            policy["observation_batch_size"]
        ),
        "CLAUDE_MEM_MAX_CONCURRENT_AGENTS": str(policy["max_concurrent_agents"]),
        "CLAUDE_MEM_OBSERVER_CONTEXT_WINDOW": str(policy["observer_context_window"]),
        "CLAUDE_MEM_OBSERVER_MAX_OUTPUT_TOKENS": str(
            policy["observer_max_output_tokens"]
        ),
        "CLAUDE_MEM_LLM_TIMEOUT_MS": str(policy["llm_timeout_ms"]),
        "CLAUDE_MEM_LLM_STREAM_IDLE_TIMEOUT_MS": str(
            policy["llm_stream_idle_timeout_ms"]
        ),
    }


def log_event(message: str) -> None:
    os.umask(0o077)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    with log_path.open("a") as f:
        f.write(f"{ts} {message}\n")


def main() -> int:
    os.umask(0o077)
    args = sys.argv[1:]
    if args == ["--init-policy"]:
        init_policy()
        return 0
    check_only = args == ["--check"]
    if args and args not in (["--check"], ["--ensure"]):
        print("Usage: guard-provider.py [--check | --ensure | --init-policy]", file=sys.stderr)
        return 2

    policy = load_policy()
    if policy.get("mode") == "allow_custom":
        print("OK provider-policy mode=allow_custom")
        return 0

    if not settings_path.exists():
        print(f"MISSING {settings_path}", file=sys.stderr)
        return 1

    original = settings_path.read_bytes()
    cfg = json.loads(original)
    want = expected_settings(policy)
    drifted = [k for k, v in want.items() if cfg.get(k) != v]

    if not drifted:
        if check_only:
            print(f"OK provider={cfg.get('CLAUDE_MEM_PROVIDER')} model={cfg.get('CLAUDE_MEM_OPENAI_COMPAT_MODEL')}")
        return 0

    summary = ", ".join(
        f"{k}={cfg.get(k)!r}->{want[k]!r}" if "KEY" not in k else f"{k}=<drift>"
        for k in drifted
    )
    if check_only:
        print(f"DRIFT {summary}")
        return 1

    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    updated = {**cfg, **want}
    with tempfile.NamedTemporaryFile(dir=state_dir, prefix="guard-before-", delete=False) as b:
        b.write(original)
        backup_name = b.name
    with tempfile.NamedTemporaryFile(dir=settings_path.parent, mode="w", delete=False) as f:
        json.dump(updated, f, indent=2)
        f.write("\n")
        tmp_name = f.name
    os.chmod(tmp_name, 0o600)
    if settings_path.read_bytes() != original:
        Path(tmp_name).unlink(missing_ok=True)
        print("Settings changed during guard run; skipping.", file=sys.stderr)
        return 1
    os.replace(tmp_name, settings_path)
    msg = f"RESTORED provider drift ({len(drifted)} key(s)): {summary} [backup={backup_name}]"
    log_event(msg)
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

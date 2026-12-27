"""Entry point for local-ai-tune CLI."""

import json
import os
import sys
from pathlib import Path

from .cli import parse_args
from .detect import detect_system, scan_model_dirs, detect_json
from .probe import probe_all, probe_all_json
from .sweep import SweepConfig, run_sweep, run_sweep_json
from .score import score_from_file, score_json
from .guardrails import generate_all_guardrails, generate_settings, generate_pre_tool_use_hook
from .launcher import generate_launcher
from .profile import generate_all_profiles
from .wrapper import generate_claude_env_wrapper
from .verify import run_verify, verify_json


def cmd_detect(args):
    """Handle 'detect' command."""
    dirs = getattr(args, 'model_dir', None)
    deep = getattr(args, 'deep', False)

    if getattr(args, 'json_output', False):
        print(detect_json(dirs, deep))
    else:
        system = detect_system()
        if dirs:
            system.model_files = scan_model_dirs(dirs)

        # Print summary
        print(f"OS: {system.os_name} {system.os_release} ({system.arch})")
        print(f"CPU: {system.cpu_model} ({system.cpu_cores} cores, {system.cpu_threads} threads)")
        print(f"RAM: {system.ram_total // 1024}GB total, {system.ram_available // 1024}GB available")

        gpu = system.gpu
        if gpu.vram_total:
            print(f"GPU: {gpu.vendor} {gpu.model} ({gpu.vram_total // 1024}GB VRAM)")
        else:
            print("GPU: None detected (CPU-only mode)")

        if system.model_files:
            model_files = [m for m in system.model_files if m.get('path')]
            print(f"\nModel files found: {len(model_files)}")
            for m in model_files[:10]:
                print(f"  {m['path']} ({m.get('size_mb', '?')}MB, {m.get('format', '?')})")
            if len(model_files) > 10:
                print(f"  ... and {len(model_files) - 10} more")
        else:
            print("\nNo model files found. Use --model-dir to specify search paths.")


def cmd_probe(args):
    """Handle 'probe' command."""
    backends = getattr(args, 'backends', ['llama.cpp'])
    models = getattr(args, 'models', None)
    dry_run = getattr(args, 'dry_run', False)
    json_out = getattr(args, 'json_output', False)

    if dry_run:
        print(f"Would probe backends: {backends}")
        if models:
            print(f"Would probe models: {models}")
        print("Use --dry-run=false to execute.")
        return

    system = detect_system() if not models else None
    if json_out:
        print(probe_all_json(backends, models, system))
    else:
        results = probe_all(backends, models, system)
        for backend, info in results.items():
            if backend == "models":
                continue
            status = "available" if info.get("available") else "not found"
            print(f"{backend}: {status}")
            if info.get("available"):
                print(f"  Version: {info.get('version', '?')[:50]}")
                print(f"  Formats: {', '.join(info.get('model_formats', []))}")
                print(f"  KV quant: {'yes' if info.get('supports_kv_quant') else 'no'}")
                print(f"  Speculative: {'yes' if info.get('supports_speculative_decoding') else 'no'}")


def cmd_sweep(args):
    """Handle 'sweep' command."""
    backend = getattr(args, 'backend', 'llama.cpp')
    model = getattr(args, 'model', None)
    dry_run = getattr(args, 'dry_run', False)
    skip_runs = getattr(args, 'skip_runs', False)
    json_out = getattr(args, 'json_output', False)

    if not model:
        # Auto-detect model
        system = detect_system()
        model_files = [m['path'] for m in system.model_files if m.get('path')]
        if model_files:
            model = model_files[0]
            print(f"Using auto-detected model: {model}")
        else:
            print("ERROR: No model specified and none detected. Use --model <path>")
            sys.exit(1)

    ngl_range = getattr(args, 'ngl_range', [30, 100])
    ctx_range = getattr(args, 'ctx_range', [4096, 131072])
    threads_range = getattr(args, 'threads_range', [1, 128])

    config = SweepConfig(
        backend=backend,
        model_path=model,
        params=[],
        dry_run=dry_run,
        skip_runs=skip_runs,
        timeout_per_run=300,
    )

    if json_out:
        print(run_sweep_json(config, detect_system()))
    else:
        results = run_sweep(config, detect_system())
        print(f"Sweep generated: {len(results)} configurations")
        if dry_run or skip_runs:
            print("\nDry run — no benchmarks executed. First 5 configs:")
            for r in results[:5]:
                print(f"  {r.config_hash}: {json.dumps(r.params, default=str)[:100]}")
        else:
            for r in results:
                if r.errors:
                    print(f"  {r.config_hash}: FAILED ({', '.join(r.errors[:2])})")
                else:
                    print(f"  {r.config_hash}: {r.tokens_per_second:.1f} tok/s, TTFT {r.ttft_ms:.0f}ms")


def cmd_score(args):
    """Handle 'score' command."""
    results_file = getattr(args, 'results', 'generated/results.json')
    top_n = getattr(args, 'top', 10)
    json_out = getattr(args, 'json_output', False)

    scores = score_from_file(results_file, top_n=top_n)

    if json_out:
        print(json.dumps(scores, indent=2, default=str))
    else:
        print(f"Top {top_n} configurations:")
        print("-" * 80)
        for s in scores:
            print(f"#{s['rank']} [{s['backend']}] {s['model_path']}")
            print(f"    Score: {s['composite_score']} | {s['summary']}")
            print()


def cmd_guard(args):
    """Handle 'guard' command."""
    output = getattr(args, 'output', 'generated/settings.json')
    hook_output = getattr(args, 'hook_output', 'generated/hook-pre_tool_use.sh')
    workspace = getattr(args, 'workspace', '.')
    json_out = getattr(args, 'json_output', False)

    result = generate_all_guardrails(workspace, os.path.dirname(output))

    # Write settings
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    with open(output, 'w') as f:
        json.dump(result["settings"], f, indent=2)
    print(f"Settings written: {output}")

    # Write hook
    Path(hook_output).parent.mkdir(parents=True, exist_ok=True)
    with open(hook_output, 'w') as f:
        f.write(result["hook"])
    os.chmod(hook_output, 0o755)
    print(f"Hook written: {hook_output}")

    if json_out:
        print(json.dumps({"settings": output, "hook": hook_output}, indent=2))


def cmd_launcher(args):
    """Handle 'launcher' command."""
    config = getattr(args, 'config', 'generated/settings.json')
    output = getattr(args, 'output', 'generated/launcher.sh')
    workspace = getattr(args, 'workspace', '.')
    json_out = getattr(args, 'json_output', False)

    path = generate_launcher(config, output, workspace)
    print(f"Launcher written: {path}")

    if json_out:
        print(json.dumps({"launcher": path}, indent=2))


def cmd_profile(args):
    """Handle 'profile' command."""
    results = getattr(args, 'results', 'generated/results.json')
    output = getattr(args, 'output', 'generated/profiles.json')
    json_out = getattr(args, 'json_output', False)

    result = generate_all_profiles(results_file=results, output_path=output)
    print(f"Generated {result['count']} profiles → {output}")


def cmd_wrapper(args):
    """Handle 'wrapper' command."""
    settings = getattr(args, 'settings', 'generated/settings.json')
    output = getattr(args, 'output', 'generated/claude-env-wrapper.sh')
    workspace = getattr(args, 'workspace', '.')
    json_out = getattr(args, 'json_output', False)

    path = generate_claude_env_wrapper(settings, output, workspace)
    print(f"Wrapper written: {path}")


def cmd_verify(args):
    """Handle 'verify' command."""
    settings = getattr(args, 'settings', 'generated/settings.json')
    backup = getattr(args, 'backup', 'generated/.backup')
    json_out = getattr(args, 'json_output', False)

    report = run_verify(settings_path=settings, backup_path=backup)

    if json_out:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(f"Verification: {report['summary']}")
        for check in report['checks']:
            status = "✓" if check['passed'] else ("⚠" if check.get('level') == 'warning' else "✗")
            print(f"  {status} {check['name']}: {check['message']}")
            if check.get('fix'):
                print(f"    Fix: {check['fix']}")

        if report.get('backup_exists'):
            print(f"\nBackup available: {report['backup_path']}")
            print(f"Rollback: local-ai-tune verify --rollback")


def cmd_run(args):
    """Handle 'run' command — full pipeline."""
    backend = getattr(args, 'backend', 'llama.cpp')
    models = getattr(args, 'models', None)
    dry_run = getattr(args, 'dry_run', False)
    do_guard = getattr(args, 'guard', False)
    workspace = getattr(args, 'workspace', '.')
    output_dir = getattr(args, 'output_dir', 'generated')
    json_out = getattr(args, 'json_output', False)

    os.makedirs(output_dir, exist_ok=True)

    print("=" * 60)
    print("local-ai-tune full pipeline")
    print(f"Backend: {backend} | Models: {models or 'auto-detect'} | Dry run: {dry_run}")
    print("=" * 60)

    # Step 1: Detect
    print("\n[1/4] Detecting hardware and models...")
    system = detect_system()
    if models:
        system.model_files = [{"path": m, "format": "unknown"} for m in models]
    else:
        system.model_files = scan_model_dirs()
    print(f"  GPU: {system.gpu.vendor} {system.gpu.model or '?'} ({system.gpu.vram_total // 1024}GB VRAM)" if system.gpu.vram_total else "  GPU: CPU-only")
    print(f"  RAM: {system.ram_total // 1024}GB | Threads: {system.cpu_threads}")

    # Step 2: Probe
    print("\n[2/4] Probing backends...")
    if dry_run:
        print("  (dry run — skipping probe execution)")
        probe_results = {"llama.cpp": {"available": True, "notes": ["Dry run"]}}
    else:
        probe_results = probe_all(["llama.cpp"], models, system)
        for name, info in probe_results.items():
            if isinstance(info, dict) and "available" in info:
                status = "✓" if info.get("available") else "✗"
                print(f"  {status} {name}")

    # Step 3: Sweep
    print("\n[3/4] Sweeping parameters...")
    model_path = models[0] if models else (system.model_files[0].get("path") if system.model_files else None)
    if not model_path:
        if dry_run:
            print("  (no model file found — generating sweep config template only)")
            model_path = "/path/to/model.gguf"  # Placeholder for dry-run
        else:
            print("  ERROR: No model to sweep")
            sys.exit(1)

    if dry_run:
        config = SweepConfig(
            backend=backend,
            model_path=model_path,
            params=[],
            dry_run=True,
            skip_runs=True,
        )
        results = run_sweep(config, system)
        print(f"  Generated {len(results)} configurations (dry run)")
    else:
        config = SweepConfig(
            backend=backend,
            model_path=model_path,
            params=[],
            dry_run=False,
            skip_runs=False,
            timeout_per_run=60,
            warmup_runs=1,
            measurement_runs=2,
        )
        results = run_sweep(config, system)
        print(f"  Completed {len(results)} configurations")

    # Save results
    results_path = f"{output_dir}/results.json"
    with open(results_path, 'w') as f:
        json.dump([r.__dict__ if hasattr(r, '__dict__') else r for r in results], f, indent=2, default=str)
    print(f"  Results saved: {results_path}")

    # Step 4: Score
    print("\n[4/4] Scoring results...")
    scores = score_from_file(results_path, top_n=5)
    print(f"  Top configuration:")
    if scores:
        top = scores[0]
        print(f"    #{top['rank']} [{top['backend']}] Score: {top['composite_score']}")
        print(f"    {top['summary']}")

    # Generate guardrails if requested
    if do_guard:
        print("\n[Guardrails] Generating guardrail configuration...")
        guard_result = generate_all_guardrails(workspace, output_dir)
        settings_path = f"{output_dir}/settings.json"
        with open(settings_path, 'w') as f:
            json.dump(guard_result["settings"], f, indent=2)

        hook_path = f"{output_dir}/hook-pre_tool_use.sh"
        with open(hook_path, 'w') as f:
            f.write(guard_result["hook"])
        os.chmod(hook_path, 0o755)
        print(f"  Settings: {settings_path}")
        print(f"  Hook: {hook_path}")

    # Generate launcher
    print("\n[Launcher] Generating pinned launcher...")
    launcher_path = f"{output_dir}/launcher.sh"
    generate_launcher(f"{output_dir}/settings.json", launcher_path, workspace)
    print(f"  Launcher: {launcher_path}")

    # Generate wrapper
    print("\n[Wrapper] Generating Claude Code environment wrapper...")
    wrapper_path = f"{output_dir}/claude-env-wrapper.sh"
    generate_claude_env_wrapper(f"{output_dir}/settings.json", wrapper_path, workspace)
    print(f"  Wrapper: {wrapper_path}")

    # Generate profiles
    print("\n[Profiles] Generating per-model profiles...")
    profile_path = f"{output_dir}/profiles.json"
    profile_result = generate_all_profiles(system=system, results_file=results_path, output_path=profile_path)
    print(f"  Profiles: {profile_path} ({profile_result['count']} models)")

    # Verify
    print("\n[Verify] Running verification...")
    report = run_verify(
        settings_path=f"{output_dir}/settings.json",
        hook_path=f"{output_dir}/hook-pre_tool_use.sh",
    )
    print(f"  {report['summary']}")

    print("\n" + "=" * 60)
    print("Pipeline complete!")
    print(f"Output directory: {output_dir}/")
    print(f"  - settings.json        (guardrail configuration)")
    print(f"  - hook-pre_tool_use.sh  (PreToolUse hook)")
    print(f"  - launcher.sh          (pinned launcher)")
    print(f"  - claude-env-wrapper.sh (Claude Code env wrapper)")
    print(f"  - profiles.json        (per-model optimization profiles)")
    print(f"  - results.json         (benchmark results)")
    print("=" * 60)


def main(argv=None):
    """Main entry point."""
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("auto","bench","report","models","fetch","doctor","setup"):
        from .arena import main as arena_main
        raise SystemExit(arena_main(argv))
    if argv and argv[0] in ("run","sweep") and not set(argv).intersection({"--dry-run","--skip-runs","--help","-h"}):
        raise SystemExit("Legacy sweep disabled: server logs are not token timings. Use local-ai-tune auto or bench.")
    args = parse_args(argv)

    if not args.command:
        parse_args(["--help"])
        return

    commands = {
        "detect": cmd_detect,
        "probe": cmd_probe,
        "sweep": cmd_sweep,
        "score": cmd_score,
        "guard": cmd_guard,
        "launcher": cmd_launcher,
        "profile": cmd_profile,
        "wrapper": cmd_wrapper,
        "verify": cmd_verify,
        "run": cmd_run,
    }

    handler = commands.get(args.command)
    if not handler:
        print(f"Unknown command: {args.command}")
        sys.exit(1)

    handler(args)


if __name__ == "__main__":
    main()

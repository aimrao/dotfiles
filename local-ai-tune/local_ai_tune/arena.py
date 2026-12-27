"""Serial, loopback-only inference trials for a single Radeon."""

import argparse
import contextlib
import fcntl
import json
import os
import platform
import shutil
import signal
import socket
import statistics
import subprocess as sp
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .cases import CASES, TOOL
from .download import fetch

HOME = Path.home()
ROOT = Path(os.environ.get("AI_DIR", HOME / "AI"))
MODELS = ROOT / "models"
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "local-ai-tune"
CAT = json.loads(Path(__file__).with_name("catalog.json").read_text())
BASE = "Qwen3.6-35B-A3B-Q4_K_M.gguf"
DEFAULTS = ["current"]
median = statistics.median


def api(port, path, data=None, timeout=120):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/" + path,
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        req, timeout=timeout
    )


def request(
    port,
    model,
    prompt,
    limit=128,
    stream=False,
    tool=False,
    thinking=False,
    metadata=None,
):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": limit,
        "stream": stream,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    if stream:
        payload["stream_options"] = {"include_usage": True}
    if tool:
        payload.update(tools=[TOOL], tool_choice="auto")
    start = time.perf_counter()
    with api(port, "v1/chat/completions", payload) as response:
        if not stream:
            body = json.load(response)
            choice = body["choices"][0]
            msg = choice["message"]
            if metadata is not None:
                metadata.update(
                    finish=choice.get("finish_reason"),
                    elapsed=round(time.perf_counter() - start, 3),
                    tokens=(body.get("usage") or {}).get("completion_tokens"),
                )
            if tool:
                return msg.get("tool_calls", [])
            return (msg.get("content") or "").strip()
        first = last = None
        usage = {}
        pieces = []
        for line in response:
            if time.perf_counter() - start > 150:
                raise TimeoutError("stream exceeded 150s")
            if not line.startswith(b"data:"):
                continue
            entry = line[5:].strip()
            if entry == b"[DONE]":
                break
            event = json.loads(entry)
            if "error" in event:
                raise ValueError(str(event["error"])[:140])
            usage = event.get("usage") or usage
            for ch in event.get("choices", []):
                delta = ch.get("delta", {})
                content = delta.get("content") or ""
                if content or delta.get("reasoning_content"):
                    last = time.perf_counter()
                    if first is None:
                        first = last
                    pieces.append(content)
    count = usage.get("completion_tokens", 0)
    if not first or count < 32 or last <= first or not "".join(pieces).strip():
        raise ValueError(f"No measurable stream: {count} tokens, {len(pieces)} chunks")
    return {
        "tokens": count,
        "ttft_ms": round(1000 * (first - start), 1),
        "tps": round((count - 1) / (last - first), 2),
        "wall_s": round(last - start, 3),
        "overall_tps": round(count / (last - start), 2),
        "prompt_tokens": usage.get("prompt_tokens"),
    }


def trials(port, model, repeats, thinking=False):
    request(port, model, "Respond only OK.", 16)
    speed = []
    workloads = {
        "code": "Write a complete Go command line program using a bounded worker pool to process log files with cancellation and error handling. Provide at least 400 tokens, code only.",
        "prose": "Explain how write-ahead logging in SQLite works, using a concrete timeline of reads and writes, crash recovery and checkpoints. Write at least 400 words.",
    }
    for n in range(repeats):
        for kind, task in workloads.items():
            sample = request(port, model, f"Trial {n + 1}. {task}", 192, True)
            speed.append(dict(workload=kind, **sample))
    checks = {}
    for key, prompt, judge in CASES:
        meta = {}
        response = request(
            port,
            model,
            prompt,
            min(3072, thinking) if thinking else 128,
            thinking=bool(thinking),
            metadata=meta,
        )
        try:
            passed = judge(response)
        except (ValueError, TypeError):
            passed = False
        checks[key] = {"passed": passed, "answer": response[:220], **meta}
    try:
        calls = request(
            port,
            model,
            "Use lookup_order for order EZ-347. Call it exactly once.",
            tool=True,
        )
        func = calls[0]["function"]
        args = func["arguments"]
        ok = (
            len(calls) == 1
            and func["name"] == "lookup_order"
            and (json.loads(args) if isinstance(args, str) else args)
            == {"order_id": "EZ-347"}
        )
        checks["tool"] = {"passed": ok, "answer": str(calls)[:180]}
    except (IndexError, KeyError, TypeError, ValueError, urllib.error.HTTPError) as e:
        checks["tool"] = {"passed": False, "answer": str(e)}
    return dict(
        samples=speed,
        checks=checks,
        passed=sum(int(x["passed"]) for x in checks.values()),
        total=len(checks),
        **{k: median(x[k] for x in speed) for k in ("tps", "overall_tps", "ttft_ms")},
    )


def hardware():
    info = {"kernel": platform.release(), "cpu_threads": os.cpu_count()}
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            info["cpu"] = line.split(":", 1)[1].strip()
            break
    info["ram_mib"] = (
        int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]) // 1024
    )
    if shutil.which("llama-server"):
        r = sp.run(
            ["llama-server", "--list-devices"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        info["gpu"] = [
            x.strip() for x in (r.stdout + r.stderr).splitlines() if "MiB" in x
        ]
    return info


@contextlib.contextmanager
def memory(row):
    files = list(Path("/sys/class/drm").glob("card*/device/mem_info_vram_used"))
    done = threading.Event()

    def sample():
        while not done.is_set():
            for f in files:
                try:
                    row["peak_vram_mib"] = max(
                        row.get("peak_vram_mib", 0), int(f.read_text()) // 1048576
                    )
                except (ValueError, OSError):
                    pass
            done.wait(0.25)

    t = threading.Thread(target=sample, daemon=True)
    t.start()
    try:
        yield
    finally:
        done.set()
        t.join()


def cli_args(engine, path, port, ctx):
    bind = ["--host", "127.0.0.1", "--port", str(port)]
    if engine in ("llama", "preset"):
        extra = ["--load-mode", "none", "-ub", "2048"]
        if engine == "preset":
            ctx = 81920
            extra += ["-t", "4", "-tb", "8", "-fitt", "512"]
            template = (
                Path(__file__).resolve().parents[2]
                / "llama/templates/qwen3.6-35b-a3b-claude-code.jinja"
            )
            if not template.exists():
                template = HOME / "dotfiles/llama/templates" / template.name
            if not template.is_file():
                raise ValueError("Missing dotfiles Claude template")
            extra += ["--chat-template-file", str(template)]

        return [
            "llama-server",
            "-m",
            str(path),
            *bind,
            "-c",
            str(ctx),
            "-np",
            "1",
            "-ngl",
            "auto",
            "-fa",
            "on",
            "-ctk",
            "q4_0",
            "-ctv",
            "q4_0",
            "--jinja",
            "--no-webui",
            *extra,
        ]
    if engine == "strata":
        return [
            "strata",
            "launch",
            "--family",
            "qwen36",
            "--model",
            "ud-q4_k_xl",
            "--model-path",
            str(path),
            "--backend",
            "amd",
            "--vram-reserve-mib",
            "3072",
            "--vision",
            "off",
            "--context",
            str(ctx),
            "--parallel",
            "1",
            "--access",
            "local",
            "--port",
            str(port),
            "--no-api-key",
            "--tune",
            "skip",
            "--no-tui",
            "--yes",
        ]
    return [
        engine,
        "serve",
        str(path),
        *bind,
        "--max-context",
        str(ctx),
        "--reasoning-effort",
        "none",
        "--vram-reserve-mib",
        "3072",
    ]


@contextlib.contextmanager
def server(engine, path, ctx, log):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cmd = cli_args(engine, path, port, ctx)
    if engine == "strata":
        status = sp.run(
            ["strata", "launch", "--status", "--output", "json"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if status.returncode or json.loads(status.stdout)["running"]:
            raise RuntimeError("Strata already running")
    with log.open("w") as f:
        print("Command:", cmd, file=f, flush=True)
        p = sp.Popen(
            cmd, stdout=f, stderr=sp.STDOUT, start_new_session=True, stdin=sp.DEVNULL
        )
        try:
            until = time.monotonic() + 300
            while time.monotonic() < until:
                if p.poll() is not None and (p.returncode or engine != "strata"):
                    raise RuntimeError(f"Process exited {p.returncode}, see {log}")
                try:
                    with api(port, "v1/models", timeout=3) as r:
                        model = json.load(r)["data"][0]["id"]
                    break
                except (OSError, KeyError, ValueError, IndexError):
                    time.sleep(1)
            else:
                raise TimeoutError(f"No server after 300 seconds, see {log}")
            yield port, model
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(12)
                except sp.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
            if engine == "strata" and p.returncode == 0:
                sp.run(
                    ["strata", "launch", "--stop"],
                    stdout=f,
                    stderr=f,
                    timeout=45,
                    check=True,
                )


def rank(rows, quality):
    good = [r for r in rows if "passed" in r]
    for r in good:
        speed = r["tps"] / max(x["tps"] for x in good)
        latency = min(x["ttft_ms"] for x in good) / max(0.01, r["ttft_ms"])
        r["score"] = round(
            100
            * (
                quality * r["passed"] / r["total"]
                + (1 - quality) * (0.8 * speed + 0.2 * latency)
            ),
            2,
        )
    return sorted(good, key=lambda x: (x["score"], x["passed"], x["tps"]), reverse=True)


def report(rows, quality):
    ranked = rank(rows, quality)
    print("Backend  Model       tok/s  TTFT ms  Checks  Tools  Score   MiB")
    for r in ranked:
        print(
            f"{r['backend']:8} {r['key']:9} {r['tps']:7.1f} {r['ttft_ms']:8.0f}  {r['passed']:2}/{r['total']}   {'yes' if r['checks']['tool']['passed'] else 'no ':3}   {r['score']:5.1f}  {r.get('peak_vram_mib', 0):5}"
        )
    for r in rows:
        if "error" in r:
            print("FAILED", r["backend"], r["key"], r["error"])

    def label(r):
        return r["backend"] + " / " + r["key"]

    if ranked:
        print(
            "Balanced:",
            label(ranked[0]),
            " | Fastest:",
            label(max(ranked, key=lambda r: r["tps"])),
        )
        print(
            "Best checks:",
            ", ".join(
                label(x)
                for x in ranked
                if x["passed"] == max(r["passed"] for r in ranked)
            ),
        )
        ready = [
            r
            for r in ranked
            if r["checks"]["tool"]["passed"] and r["passed"] / r["total"] >= 0.8
        ]
        print(
            "Agent candidate:",
            label(ready[0]) if ready else "none passed tool + 80% gate",
        )
    return ranked


def matrix(keys, backends):
    for key in keys:
        path = MODELS / (BASE if key == "current" else CAT[key]["file"])
        for engine in backends:
            if (
                (engine == "preset" and key == "current")
                or (engine == "llama" and path.suffix == ".gguf")
                or (engine == "strata" and key == "mtp")
                or (engine == "caldera" and key == "caldera")
            ):
                yield engine, key, path


def main(argv):
    parser = argparse.ArgumentParser(prog="local-ai-tune")
    parser.add_argument(
        "action",
        choices=["auto", "bench", "doctor", "report", "fetch", "models", "setup"],
    )
    parser.add_argument("--models", nargs="+", choices=list(CAT), default=DEFAULTS)
    parser.add_argument(
        "--backends",
        nargs="+",
        choices=["preset", "llama", "strata", "caldera"],
        default=["preset", "llama", "strata", "caldera"],
    )
    parser.add_argument("--ctx", type=int)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--quality", type=float, default=None)
    parser.add_argument("--out", type=Path, default=STATE / "latest.json")
    parser.add_argument(
        "--thinking",
        nargs="?",
        type=int,
        default=0,
        const=2048,
        metavar="TOKENS",
        help="Request reasoning on quality tasks, default 2048 tokens, cap 3072",
    )
    parser.add_argument("--dry-run", action="store_true")
    a = parser.parse_args(argv)
    if a.ctx is None:
        a.ctx = 81920 if a.models == ["current"] else 8192
    if a.quality is None:
        a.quality = (
            json.loads(a.out.read_text()).get("quality_weight", 0.65)
            if a.action == "report" and a.out.is_file()
            else 0.65
        )
    if not 0 <= a.thinking <= min(a.ctx - 1024, 3072):
        parser.error("Use 0 to disable thinking or up to 3072 tokens within context.")
    if not 0 <= a.quality <= 1 or a.repeats < 1 or a.ctx < 2048:
        parser.error("Invalid weight, repeats or context")
    if a.action == "report":
        if not a.out.is_file():
            parser.error("No saved report. Run local-ai-tune auto first.")
        report(json.loads(a.out.read_text())["rows"], a.quality)
        return
    if a.action == "models":
        print("current uses existing local weights if present")
        for k, x in CAT.items():
            print(k, x["file"], round(x["size"] / 1e9, 2), "GB")
        return
    if a.action == "doctor":
        for cmd in ("llama-server", "strata", "caldera", "basalt"):
            print(cmd, shutil.which(cmd) or "missing")
        print("Model folder:", MODELS)
        print(json.dumps(hardware(), indent=2))
        return
    plan = list(matrix(a.models, a.backends))
    if not plan:
        parser.error("No supported model/backend pairs")
    if a.dry_run:
        for b, k, p in plan:
            print(b, k, p, "local" if p.exists() else "missing")
        return
    STATE.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another benchmark is active")
        issues = {}
        if a.action in ("setup", "auto"):
            from .setup import provision

            for engine in dict.fromkeys(b for b, k, p in plan):
                try:
                    provision({engine})
                except (OSError, sp.SubprocessError, ValueError, RuntimeError) as e:
                    issues[engine] = str(e)
                    print("Setup failed:", engine, e, flush=True)
            if a.action == "setup":
                return int(bool(issues))
        if a.action in ("auto", "fetch"):
            for k in dict.fromkeys(k for b, k, p in plan):
                if a.action == "auto" and all(
                    b in issues for b, key, p in plan if key == k
                ):
                    continue
                try:
                    if k == "current" and (MODELS / BASE).exists():
                        continue
                    print("Checking", k, flush=True)
                    fetch(CAT[k], MODELS)
                except (OSError, ValueError, sp.SubprocessError) as e:
                    issues["model:" + k] = str(e)
                    print("Fetch failed:", k, e, flush=True)
            if a.action == "fetch":
                return int(bool(issues))
        if any(
            int(p.read_text()) > 5 * 1024**3
            for p in Path("/sys/class/drm").glob("card*/device/mem_info_vram_used")
        ):
            parser.error(
                "GPU busy (>5 GiB in use). Close other GPU workloads before benchmarking."
            )
        run = STATE / (time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}")
        run.mkdir(exist_ok=True)
        rows = []
        machine = hardware()
        a.out.parent.mkdir(parents=True, exist_ok=True)
        for engine, key, path in plan:
            log = run / f"{engine}-{key}.log"
            row = {
                "backend": engine,
                "key": key,
                "file": path.name,
                "context": 81920 if engine == "preset" else a.ctx,
                "log": str(log),
            }
            print("Running", engine, key, flush=True)
            try:
                if engine in issues:
                    raise RuntimeError(issues[engine])
                if "model:" + key in issues:
                    raise RuntimeError(issues["model:" + key])
                if not path.is_file():
                    raise ValueError("Missing file: " + str(path))
                with memory(row), server(engine, path, a.ctx, log) as (port, model):
                    result = trials(port, model, a.repeats, a.thinking)
                row.update(result)
                print(
                    round(row["tps"], 2),
                    "tok/s",
                    row["passed"],
                    "checks passed",
                    flush=True,
                )
            except (
                OSError,
                ValueError,
                RuntimeError,
                sp.SubprocessError,
                KeyError,
                IndexError,
                TypeError,
            ) as e:
                row["error"] = str(e)
                print(str(e), flush=True)
            rows.append(row)
            rank(rows, a.quality)
            data = {
                "suite": 2,
                "thinking": a.thinking,
                "hardware": machine,
                "ctx": a.ctx,
                "repeats": a.repeats,
                "quality_weight": a.quality,
                "rows": rows,
            }
            for dst in (run / "results.json", a.out):
                tmp = dst.with_name(dst.name + ".tmp")
                tmp.write_text(json.dumps(data, indent=2))
                tmp.replace(dst)
        report(rows, a.quality)
        print("Report:", a.out)
        return int(any("error" in r for r in rows))

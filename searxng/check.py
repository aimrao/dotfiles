"""Exercise the local search API and stdio MCP with one public query."""

import json, os, signal, subprocess, sys, urllib.request
from pathlib import Path


def main():
    source = Path(__file__).with_name("mcp.json")
    cfg = json.loads(source.read_text())
    if "--template" not in sys.argv:
        cfg = json.loads((Path.home() / ".claude.json").read_text())["mcpServers"][
            "searxng"
        ]
    if cfg["env"]["SEARXNG_MCP_BASE_URL"] != "http://127.0.0.1:8080":
        raise ValueError("Expected local SearXNG on port 8080")
    with urllib.request.urlopen("http://127.0.0.1:8080/healthz", timeout=6) as response:
        print("SearXNG health", response.status)
    p = subprocess.Popen(
        [cfg["command"], *cfg["args"]],
        env={**os.environ, **cfg["env"]},
        stdin=-1,
        stdout=-1,
        text=True,
    )

    def rpc(i, method, params):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if i:
            body["id"] = i
        print(json.dumps(body), file=p.stdin, flush=True)
        if not i:
            return
        for line in p.stdout:
            obj = json.loads(line)
            if obj.get("id") == i:
                if "error" in obj:
                    raise RuntimeError(str(obj["error"])[:160])
                return obj["result"]
        raise RuntimeError("MCP closed before responding")

    def timeout(*_):
        raise TimeoutError("MCP check timed out")

    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(90)
    try:
        rpc(
            1,
            "initialize",
            dict(
                protocolVersion="2025-03-26",
                capabilities={},
                clientInfo=dict(name="dotfiles-check", version="1"),
            ),
        )
        rpc(None, "notifications/initialized", {})
        tools = rpc(2, "tools/list", {})["tools"]
        if not any(x["name"] == "search" for x in tools):
            raise RuntimeError("Missing search tool")
        r = rpc(
            3,
            "tools/call",
            dict(
                name="search", arguments={"query": "llama.cpp GitHub", "max_results": 3}
            ),
        )
        if r.get("isError"):
            raise RuntimeError(str(r["content"])[:170])
        data = r.get("structuredContent") or json.loads(r["content"][0]["text"])
        count = data.get("result_count") or len(
            data.get("top_results") or data.get("results") or []
        )
        if not count:
            raise RuntimeError("No MCP search results. Check engine health.")
        print("MCP search successful, results", count)
    finally:
        signal.alarm(0)
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


if __name__ == "__main__":
    main()

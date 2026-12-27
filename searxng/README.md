# SearXNG for Claude Code

Fedora bootstrap runs `searxng-setup`. It uses rootless Podman, podman-compose, Python 3, uv, curl, Git and Claude Code. To verify after installation, run `searxng-setup --check`. This sends a public llama.cpp query through the registered MCP and checks for results. Start a new Claude Code session for new registrations.

Fresh installs render into `~/searxng`, publish only `127.0.0.1:8080`, connect to Valkey on the private compose network and enable HTML and JSON. The template generates a new per-machine secret. The two images and the 88plug/searxng-mcp revision are pinned. No runtime .env, keys, cache or volumes belong in Git. SearXNG forwards queries to external search engines. Keep private material out of queries.

The script preserves existing compose projects and user-level MCP registrations. Re-running starts stopped containers and leaves running ones alone. An older install may expose another interface or leave Valkey unused. Inspect `podman port searxng-core` before assuming loopback-only access. Use `searxng-setup --render DIR` in an empty directory to preview a fresh configuration. This does not start containers or register MCP.

The MCP server uses stdio and the local HTTP endpoint. It is registered at Claude Code user scope, including claude-local. It does not change Codex or other clients. Fresh installations install the pinned executable once with uv. Claude launches it directly without resolving Git dependencies at startup.

## Automatic startup after reboot

`searxng-setup` installs rootless Podman Quadlet units from `searxng/quadlet/` into `~/.config/containers/systemd/` (`searxng-valkey.container` and `searxng-core.container`) and enables user lingering (`loginctl enable-linger`). `searxng-core.service` requires and starts after `searxng-valkey.service`. Both use pinned image digests, `Pull=never`, container health checks with `HealthOnFailure=kill`, and systemd `Restart=on-failure`, while preserving existing `~/searxng/core-config/settings.yml` and named volumes (`searxng_core-data`, `searxng_valkey-data`).

Verify status without starting Qwen 35B using `ai-start --check`. Run `searxng-setup --check` to execute a live MCP search query.

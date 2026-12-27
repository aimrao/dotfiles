# Dotfiles

Personal workstation configuration for Fedora Linux, with a lighter macOS
variant. The Fedora setup targets an AMD desktop: Radeon RX 9070 XT (16 GB,
RDNA4), Ryzen 7 5800X3D and 32 GB RAM.

## Contents

- Zsh + Starship, with autosuggestions, syntax highlighting and Git aliases
- tmux (prefix `Ctrl-a`)
- Neovim (plugins managed by lazy.nvim, pinned in `nvim/lazy-lock.json`)
- Alacritty with JetBrains Mono Nerd Font
- Local AI (Fedora): llama.cpp (Vulkan) router with two Qwen vision models,
  Open WebUI and Claude Code
- Media tooling (Fedora): full FFmpeg, VAAPI H.264/HEVC encode, ExifTool,
  osmium, multilingual Noto fonts, uv
- DolbyLive 5.1 over optical S/PDIF (Fedora x86_64)

## Installation

```bash
git clone https://github.com/aimrao/dotfiles.git ~/dotfiles
cd ~/dotfiles
./bootstrap.sh
```

`bootstrap.sh` runs `bootstrap/fedora.sh` on Fedora or `bootstrap/macos.sh` on
macOS. Run it as your normal user, not as root (the Fedora script refuses
root); it asks for `sudo` when needed. Both scripts are idempotent and safe to
re-run.

**Fedora** (`bootstrap/fedora.sh`):

- Runs `dnf upgrade`, enables RPM Fusion (free and nonfree) and installs the CLI,
  development, AMD Vulkan/OpenCL, audio and media packages.
- Sets up Flathub and installs EasyEffects and Discord.
- Installs Starship, the Zsh plugins (into `~/.zsh`), JetBrains Mono Nerd Font
  and Claude Code.
- Clones llama.cpp into `~/src/llama.cpp`, builds it from `master` with Vulkan,
  and links `llama-server`, `llama-cli` and `llama-bench` into `~/.local/bin`.
- Makes Zsh the login shell, links the dotfiles (table below) and enables the
  `dolbylive` user service.
- Ends with a verification report: tool versions, GPU devices, FFmpeg
  encoders/filters, VAAPI entrypoints, font coverage and links.
- Does not download models (use `ai-models`) or install DaVinci Resolve.

**macOS** (`bootstrap/macos.sh`) installs Homebrew, the CLI tools, Starship,
Alacritty, the Nerd Font and the Zsh plugins, then makes Zsh the login shell and
links the shared dotfiles. It does not build llama.cpp or install Claude Code
or Podman, so the local AI stack is Fedora-only.

When the bootstrap finishes, log out and back in so Zsh becomes your shell. On
Fedora, continue with [Local AI](#local-ai).

### Linked files

Files are symlinked into place rather than copied, so keep the clone where it
is. If you move it, re-run `./bootstrap.sh`. Any existing file at a target path
is first moved to `<target>.backup.<timestamp>`.

| Repository path                     | Linked to                              | OS            |
| ----------------------------------- | -------------------------------------- | ------------- |
| `zsh/.zshrc`                        | `~/.zshrc`                             | Fedora, macOS |
| `tmux/.tmux.conf`                   | `~/.tmux.conf`                         | Fedora, macOS |
| `starship/starship.toml`            | `~/.config/starship.toml`              | Fedora, macOS |
| `alacritty/alacritty.toml`          | `~/.config/alacritty/alacritty.toml`   | Fedora, macOS |
| `nvim/`                             | `~/.config/nvim`                       | Fedora, macOS |
| `scripts/ai-start`, `ai-stop`, `ai-models`, `claude-local` | `~/.local/bin/`   | Fedora, macOS |
| `claude/settings.json`              | `~/.claude/settings.json`              | Fedora        |
| `dolbylive/config` | `~/.config/dolbylive/config` (initial copy) | Fedora |

`llama/presets.ini` and `llama/templates/` are not linked; `ai-start` reads
them from the clone. `.zshrc` puts `~/.local/bin` on `PATH`.

## Updating

```bash
cd ~/dotfiles
git pull
./bootstrap.sh       # upgrade packages, rebuild llama.cpp from master, re-link
ai-models            # fetch model files that are new or still missing
ai-stop && ai-start  # restart on the new llama-server build and presets
```

- `ai-models` never re-downloads or replaces a file that already exists. To
  replace a model, delete its file in `~/AI/models` and run `ai-models` again.
  `ai-models --verify` reports whether local files still match Hugging Face.
- After `./bootstrap.sh` rebuilds llama.cpp, restart with `ai-stop && ai-start`.
  Otherwise the running router stays on the old build while newly loaded models
  start from the new one.
- After editing `llama/presets.ini`, running `ai-start` again is enough: it
  re-renders the presets and tells the running router to reload its model list.

## Local AI

Fedora bootstrap also sets up [SearXNG and Valkey](searxng/README.md) with Claude Code MCP. Verify with `searxng-setup --check`.

Run `local-ai-tune auto` for the [Fedora Radeon benchmark](local-ai-tune/README.md). Preview downloads and test pairs with `local-ai-tune auto --dry-run`.

Fedora only. `bootstrap/fedora.sh` builds llama.cpp, Podman runs Open WebUI,
and the `ai-*` scripts download, start and stop everything.

Quick start after the bootstrap:

```bash
ai-models     # download the models into ~/AI/models (resumable)
ai-start      # start the llama-server router and Open WebUI
claude-local  # Claude Code on the local 35B model
```

- Open WebUI is at <http://127.0.0.1:3000>. On first visit you create its admin
  account. It runs in the Podman container `local-ai-webui` and keeps its data
  in the Podman volume `open-webui`.
- Models load on their first request, so the first reply after `ai-start` or
  after switching models takes noticeably longer.

[sanjaya](https://github.com/aimrao/sanjaya), a local photo/video organizer and
reel maker, selects `Qwen3.5-9B-UD-Q4_K_XL` for bulk
tagging and `Qwen3.6-35B-A3B-Q4_K_M` for planning and critique.

### Models

| Router model id          | Role                                                | Files in `~/AI/models`                                          | Runtime                                                                      |
| ------------------------ | --------------------------------------------------- | --------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `Qwen3.6-35B-A3B-Q4_K_M` | Claude Code; director/critic (planning, critiques)  | `Qwen3.6-35B-A3B-Q4_K_M.gguf`, `Qwen3.6-35B-A3B-mmproj-F16.gguf` | 131072 ctx, 1 slot, q4_0 KV, Claude Code chat template, partial MoE CPU offload |
| `Qwen3.5-9B-UD-Q4_K_XL`  | Fast bulk vision tagging (photos, contact sheets)   | `Qwen3.5-9B-UD-Q4_K_XL.gguf`, `Qwen3.5-9B-mmproj-F16.gguf`       | 65536 ctx over 4 slots (16384 each), q8_0 KV, sized to fit in VRAM, thinking off by default |

Both models accept images and cap each image at 1024 tokens (about one
megapixel). Only one model is loaded at a time (`--models-max 1`), and
requesting the other model unloads the current one.

Sources:
[`lmstudio-community/Qwen3.6-35B-A3B-GGUF`](https://huggingface.co/lmstudio-community/Qwen3.6-35B-A3B-GGUF)
for the 35B Q4_K_M weights,
[`unsloth/Qwen3.6-35B-A3B-GGUF`](https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF)
for its projector, and
[`unsloth/Qwen3.5-9B-GGUF`](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF)
for the 9B weights and projector. Projectors do not depend on the text quant.
Both unsloth repos name their projector `mmproj-F16.gguf`, so `ai-models`
renames it per model.

### Commands

| Command              | What it does                                                                                       |
| -------------------- | -------------------------------------------------------------------------------------------------- |
| `ai-models`          | Downloads missing model files. Resumes partial downloads and verifies SHA-256 before use. Never touches files that already exist. |
| `ai-models --list`   | Shows local status without using the network.                                                      |
| `ai-models --verify` | Read-only SHA-256 check of existing files against Hugging Face.                                    |
| `ai-start`           | Renders the presets, starts the llama-server router and Open WebUI, and prints each model with its vision status. |
| `ai-stop`            | Stops Open WebUI, the router and every model process it spawned.                                   |
| `claude-local`       | Runs Claude Code against `Qwen3.6-35B-A3B-Q4_K_M` (needs `ai-start` first). Arguments pass through to `claude`. |

- `ai-models director` or `ai-models tagger` limits the run to one model.
  `HF_TOKEN` and `HF_ENDPOINT` are honoured.
- `AI_DIR` (default `~/AI`) relocates the models, rendered presets, log and PID
  file for `ai-models`, `ai-start` and `ai-stop`.
- `claude-local` runs Claude Code with the local Qwen 35B preset. It uses Python 3 and a temporary authenticated loopback relay to the llama.cpp router at `127.0.0.1:8081`. The launcher sets `CLAUDE_CODE_MAX_CONTEXT_TOKENS=131072`. The server enforces 131,072 tokens including prompts, tools, reasoning and output. Keep Qwen as a custom model without an Opus behavesAs mapping so /context and usage JSON reflect the local window. In print mode (-p or --print), the launcher filters only the structured unrecognized_model diagnostic naming this exact Qwen ID. QWEN_DIAGNOSTICS=1 restores it. Interactive sessions and native debug logs are unchanged. Avoid modelOverrides aliases for Qwen because they change the reported context window. Qwen preloads on router startup, reserving GPU memory earlier. Remove load-on-startup from the 35B preset to return to lazy loading. The relay exports its loopback address for the Obsidian and Claude-Mem startup hooks.
- The default `QWEN_REASONING=auto` checks the latest turn. Greetings, thanks, short literal echoes and short single-line requests starting with `Translate to English:`, `Translate to Hindi:`, `Fix spelling:`, `Uppercase:` or `Lowercase:` skip reasoning. Other requests and tool results keep reasoning enabled. A formatting instruction asks for exact answers when requested. The relay does not log prompts.
- Reasoning turns use at most 4,096 thinking tokens per model call. The relay honors lower requested budgets and keeps room for a final answer. This does not limit total answer length or the number of calls in a tool session.
- Large requests (JSON at least 64 KiB) are counted by the local llama.cpp messages tokenizer after the template instructions are added. The relay limits output to the remaining window with one token of margin. Claude Code uses reactive compaction for this custom model, so a true overflow receives a prompt-too-long response. No input is silently cut by the relay.
- For a standalone very large text input use `claude-local --bare -p --tools "" --system-prompt "You are a helpful assistant." < request.txt`. This optional minimal mode omits normal startup integrations. In a regular session, instructions, tool schemas, history and memory also consume context.

- Run `QWEN_REASONING=on claude-local` or `QWEN_REASONING=off claude-local` to override routing for a session. Enabling reasoning allows the model to think. It can still answer directly. Start a fresh session after changing this launcher. Other llama.cpp clients are unaffected.
- Run `python3 -B -m unittest discover -s tests -p 'test_local_*.py'` to check routing. `local-ai-tune bench --models current --backends preset --thinking 4096` tests the underlying model directly, bypassing the Claude CLI.

### How it is wired

- `llama/presets.ini` holds all per-model settings. `ai-start` renders it to
  `~/AI/llama-presets.ini` with absolute paths, because llama-server does not
  expand `$HOME`. A section whose model file is missing is skipped. A missing
  projector is commented out, so that model runs text-only until `ai-models`
  fetches it.
- The router runs as
  `llama-server --models-dir ~/AI/models --models-preset ~/AI/llama-presets.ini --models-max 1 --host 0.0.0.0 --port 8081 --metrics`.
  Upstream precedence is *CLI args > model section > `[*]`*, so model-specific
  flags must never be added to that command line.
- Other GGUF files dropped into `~/AI/models` still appear through
  `--models-dir` (model id = file name without `.gguf`) and use the `[*]`
  defaults.
- The router runs in its own process group (`setsid`). Logs go to
  `~/AI/llama-server.log` and the PID to `~/AI/llama-server.pid`.
- If the router is already running, `ai-start` reloads the model list when the
  rendered presets changed, for example after `ai-models` added files.

Tuning, all in `llama/presets.ini`:

- Vision costs the 35B model some VRAM: `--fit` reserves room for the projector,
  so slightly more MoE experts move to the CPU. For text-only speed, comment out
  its `mmproj` line.
- `image-max-tokens` trades detail for speed. Qwen-VL grounding tasks (bounding
  boxes) work best with `image-min-tokens = 1024`.

### API contract

- OpenAI-compatible base URL `http://127.0.0.1:8081/v1`, API key `local-ai`.
  The server is started without `--api-key`, so the key is not enforced.
- The router listens on all interfaces (`0.0.0.0:8081`), and Open WebUI uses host
  networking on port 3000. On Fedora Workstation the default firewall zone
  allows ports above 1024, so both are reachable from your LAN unless you
  restrict them with `firewall-cmd`.
- `GET /models` lists every model with `status.value` and
  `architecture.input_modalities` (contains `image` when vision is available).
- `POST /models/load` and `POST /models/unload` with `{"model": "<id>"}`.
- Supported per request: `"chat_template_kwargs": {"enable_thinking": false}`
  and `"response_format": {"type": "json_schema", ...}`.

### Smoke tests

```bash
API=http://127.0.0.1:8081

# Models and their modalities
curl -s "$API/models" | jq -r '.data[] | [.id, ((.architecture.input_modalities // ["text"]) | join(",")), .status.value] | @tsv'

# Test image (or use your own JPEG)
ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=1280x720 -frames:v 1 /tmp/vision-test.jpg
base64 -w0 /tmp/vision-test.jpg >/tmp/vision-test.b64

# Tagger: vision + JSON schema, thinking off
jq -n --rawfile b64 /tmp/vision-test.b64 '{
  model: "Qwen3.5-9B-UD-Q4_K_XL",
  chat_template_kwargs: {enable_thinking: false},
  response_format: {type: "json_schema", json_schema: {name: "tags", schema: {
    type: "object",
    properties: {caption: {type: "string"}, tags: {type: "array", items: {type: "string"}}},
    required: ["caption", "tags"]}}},
  messages: [{role: "user", content: [
    {type: "text", text: "Caption this image and list 5 tags."},
    {type: "image_url", image_url: {url: ("data:image/jpeg;base64," + $b64)}}]}]
}' | curl -s "$API/v1/chat/completions" -H 'Authorization: Bearer local-ai' \
    -H 'Content-Type: application/json' -d @- | jq -r '.choices[0].message.content'

# Director: same image through the 35B model
jq -n --rawfile b64 /tmp/vision-test.b64 '{
  model: "Qwen3.6-35B-A3B-Q4_K_M",
  chat_template_kwargs: {enable_thinking: false},
  messages: [{role: "user", content: [
    {type: "text", text: "Describe this image in one sentence."},
    {type: "image_url", image_url: {url: ("data:image/jpeg;base64," + $b64)}}]}]
}' | curl -s "$API/v1/chat/completions" -H 'Authorization: Bearer local-ai' \
    -H 'Content-Type: application/json' -d @- | jq -r '.choices[0].message.content'

# Explicit unload, frees VRAM
curl -s -X POST "$API/models/unload" -H 'Content-Type: application/json' \
    -d '{"model": "Qwen3.6-35B-A3B-Q4_K_M"}'

# Claude Code on the local 35B model
claude-local -p 'Reply with exactly: LOCAL QWEN OK'
```

## Media tooling

Installed by `bootstrap/fedora.sh` for the photo/video pipeline:

- RPM Fusion `ffmpeg` (swapped in for `ffmpeg-free`): `libx264`, `libx265`,
  `zscale`, `libplacebo`, `lut3d`.
- `mesa-va-drivers-freeworld`: VAAPI H.264/HEVC encode on the Radeon GPU
  (`h264_vaapi`, `hevc_vaapi`); check with `vainfo`.
- `perl-Image-ExifTool`, `libva-utils`, `osmium-tool`, `uv`.
- Noto Sans fonts for multilingual video text overlays:
  `google-noto-sans-fonts` (Latin, Greek, Cyrillic, Vietnamese),
  `google-noto-sans-cjk-fonts` (Chinese, Japanese, Korean) and the
  `google-noto-sans-<script>-fonts` packages for Arabic, Armenian, Bengali,
  Devanagari, Georgian, Hebrew, Khmer, Lao, Myanmar, Sinhala, Tamil and Thai.
  Other scripts follow the same naming (`dnf search google-noto-sans`).

The bootstrap verification step prints which encoders, filters and font
languages are available.

## DolbyLive audio

Run `bash bootstrap/dolbylive.sh` separately or use the Fedora bootstrap.
The helper verifies the SHA-256 of the [DolbyLive 1.0.0 release](https://github.com/aimrao/DolbyLive/releases/tag/v1.0.0)
and uses its installer to create the systemd user service. Existing installations
and settings are preserved. New installs use AC-3 5.1 and this desktop's onboard
optical output. Select the DolbyLive output in desktop sound settings.

On another machine, enable the digital stereo profile and replace the target
with the physical IEC958 sink name from the first command below.

```bash
pactl list short sinks
dolbylive set target alsa_output.pci-0000_2f_00.4.iec958-stereo
pactl set-default-sink dolbylive
dolbylive status
```

### Fedora shared memory

With Claude-Mem hooks installed for each client, llama-server in ~/.local/bin,
the hf CLI and an existing shared vault, run `scripts/claude-memory-setup`
or use `SETUP_LOCAL_MEMORY=1` during bootstrap. This pins and verifies the
Qwen3.5 2B Q5_K_M GGUF and routes Claude-Mem for all clients through a
key-protected CPU service on loopback port 8082. Keys stay outside Git.
Wait for queued work to finish before restarting Claude-Mem after a provider change.
Restart Antigravity to pick up new hooks. The 35B server is only needed for chat.

Every five minutes the user timer exports filtered Learned and Completed fields
and up to two recent observation titles per unfinished session to
`~/obsidian/30-Resources/Shared Chat Memory.md`. The exporter skips duplicate
text and test projects. Review shared content before syncing sensitive projects.
Fresh sessions receive up to three matching project entries. Matching uses
directory names, so use distinct project names. Clients can send injected
context to their own providers. This is selective recall, not a transcript backup.

Check with `systemctl --user status claude-mem-inference.service claude-mem-vault.timer`.
Run `systemctl --user start claude-mem-vault.service` to export immediately.

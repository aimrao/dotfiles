# Dotfiles

Personal Fedora Linux workstation configuration (with a lighter macOS variant).

## Contents

- Zsh + Starship
- tmux
- Neovim
- Alacritty
- Git configuration
- Local AI: llama.cpp (Vulkan) router with Qwen vision models, Open WebUI, Claude Code
- Media tooling: full FFmpeg, VAAPI H.264/HEVC encode, ExifTool, osmium, multilingual Noto fonts, uv
- Dolby Digital 5.1 PipeWire/ALSA setup
- systemd user services

## Installation

Clone the repository:

```bash
git clone <repo-url> ~/dotfiles
cd ~/dotfiles
./bootstrap.sh
```

`bootstrap.sh` runs `bootstrap/fedora.sh` or `bootstrap/macos.sh`. Both are
idempotent and can be re-run at any time.

## Local AI

Target machine: Radeon RX 9070 XT (16 GB, RDNA4), Ryzen 7 5800X3D, 32 GB RAM,
Fedora. `bootstrap/fedora.sh` builds llama.cpp from `master` with Vulkan and
links `llama-server` into `~/.local/bin`.

### Models

| Router model id          | Role                                                | Files in `~/AI/models`                                          | Runtime                                                                      |
| ------------------------ | --------------------------------------------------- | --------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `Qwen3.6-35B-A3B-Q4_K_M` | Claude Code; director/critic (planning, critiques)  | `Qwen3.6-35B-A3B-Q4_K_M.gguf`, `Qwen3.6-35B-A3B-mmproj-F16.gguf` | 65536 ctx, 1 slot, q4_0 KV, Claude Code chat template, partial MoE CPU offload |
| `Qwen3.5-9B-UD-Q4_K_XL`  | Fast bulk vision tagging (photos, contact sheets)   | `Qwen3.5-9B-UD-Q4_K_XL.gguf`, `Qwen3.5-9B-mmproj-F16.gguf`       | 65536 ctx over 4 slots (16384 each), q8_0 KV, fully in VRAM, thinking off by default |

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

| Command        | What it does                                                                                       |
| -------------- | -------------------------------------------------------------------------------------------------- |
| `ai-models`    | Downloads missing model files. Resumes partial downloads and verifies SHA-256 before use. Never touches files that already exist. |
| `ai-models --list` | Shows local status without using the network.                                                 |
| `ai-models --verify` | Read-only SHA-256 check of existing files against Hugging Face.                              |
| `ai-start`     | Renders the presets, starts the llama-server router and Open WebUI, and prints models with vision status. |
| `ai-stop`      | Stops Open WebUI, the router and every model process it spawned.                                   |
| `claude-local` | Runs Claude Code against `Qwen3.6-35B-A3B-Q4_K_M`.                                                 |

`ai-models director` or `ai-models tagger` limits the run to one model.
`HF_TOKEN` and `HF_ENDPOINT` are honoured. `AI_DIR` (default `~/AI`) relocates
everything.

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
  `--models-dir` and use the `[*]` defaults.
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
  The server is started without `--api-key`, so the key is not enforced. It
  listens on all interfaces.
- `GET /models` lists every model with `status.value` and
  `architecture.input_modalities` (contains `image` when vision is available).
- `POST /models/load` and `POST /models/unload` with `{"model": "<id>"}`.
- Per request: `"chat_template_kwargs": {"enable_thinking": false}` and
  `"response_format": {"type": "json_schema", ...}`.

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

# Claude Code is unchanged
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

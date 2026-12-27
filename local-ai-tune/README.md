# local-ai-tune

Run a single-user inference comparison on Fedora x86_64 with an RX 9070 XT (gfx1201). Uses the existing llama.cpp Vulkan installation, Strata's HIP engine and Caldera, an AMD fork of Basalt. Upstream Basalt requires NVIDIA Blackwell. This test never changes the production router or Claude launcher.

## Commands

After the Fedora dotfiles bootstrap, run from any directory.

```bash
local-ai-tune doctor
local-ai-tune auto --dry-run
local-ai-tune auto
local-ai-tune report
```

The default run compares the existing Qwen3.6-35B-A3B Q4_K_M in the Claude preset and plain llama.cpp only. Alternative models require explicit selection. No additional weights are downloaded if this file exists. The optional multi-engine setup requires internet, git, curl, tar, uv, CMake 3.30+, a C++ compiler, ROCm device access and llama-server. For the complete optional catalog allow about 95 GB of downloads for new weights with the original model present, plus the build and SDK. Have at least 100 GB free. Close GPU workloads first. The tool declines to start if an AMD GPU already has over 5 GiB allocated. It doesn't stop existing user jobs. Launches loopback servers one at a time. Keep the machine idle. Reports and per-engine logs stay in `~/.local/state/local-ai-tune`. The default model directory is `~/AI/models` or `$AI_DIR/models`.

```bash
# Offline rerun with installed models
local-ai-tune bench
# Re-score without additional inference
local-ai-tune report --quality 0.85
# Compare just the two engines on identical weights
local-ai-tune bench --backends llama strata --models mtp --repeats 5
# Allow extra reasoning on the quality tasks, keeping speed trials fixed
local-ai-tune bench --models current --thinking 2048
# Optional smaller Qwen quantization
local-ai-tune auto --models iq3 current --backends llama
# Use a different report path for experiments
local-ai-tune bench --models current --out /tmp/baseline.json
```

`setup` handles runtime installation only. `fetch` downloads and verifies weights only. `models` shows the pinned catalog. Existing baseline weights take precedence over the upstream download because revisions with the same filename can differ. Other downloads are resumable and checked against pinned SHA-256 digests. A failed candidate is logged and excluded from the ranking. An incomplete benchmark exits nonzero, even when other candidates succeeded.

| Key | Model | Runtime |
|---|---|---|
| current | Existing Qwen3.6 35B A3B Q4_K_M | llama.cpp and tuned Claude preset at 80K when run alone |
| 9b | Qwen3.5 9B Q5_K_M | llama.cpp |
| gemma | Gemma 4 12B IT QAT UD-Q4_K_XL | llama.cpp |
| mtp | Qwen3.6 35B A3B MTP UD-Q4_K_XL | llama.cpp and Strata |
| caldera | Qwen4 35B A3B STQ 3-bit 16GB | Caldera |
| 27b | Qwen3.8 27B UD-Q4_K_M | llama.cpp, optional |
| iq3 | Qwen3.6 35B A3B MTP UD-IQ3_XXS | llama.cpp, optional |

## Method

Each server receives a warmup, then three rounds of streamed code and prose generation, aiming for 192 output tokens per sample. Time to first token starts at the client request and ends at the first nonempty text or reasoning delta. Decode rate is (server-reported completion tokens minus one) divided by time between the first and last deltas. API buffering, speculative decoding and tokenizer differences affect this estimate. Overall wall throughput and individual results are in JSON. Peak VRAM is a device-wide sample including the desktop. Loading time is excluded. The preset reconstructs the dotfiles text settings including the Claude template and 81,920-token capacity. Its short prompts do not test filling an 80K window.

Quality uses ten deterministic checks covering code reasoning, exact formats, numerical logic, date boundaries and retrieval plus a tool-call schema test. No generated code or tool is executed. Requests use temperature zero and ask for thinking off where supported. The strict JSON tests reject Markdown fences. These are smoke tests, not a broad intelligence or coding benchmark. Inspect the saved answers before changing production.

The default score is 65% check accuracy, 28% relative median decode speed and 7% relative inverse first-token latency. Speed and latency are normalized to the best successful candidate. Changing the candidates changes the score. The agent recommendation also requires the tool check and at least 80% overall. Only the shared MTP pair isolates backend choice at the same quantization. No paid model judges or prompts from your vault are used.

## Review of the original app

The previous sweep treated process output as the first generated token, used total execution time for prompt time, and waited on a blocking stdout loop before enforcing its timeout. Its memory sample did not measure AMD VRAM. The old full run hard-coded llama.cpp during probing and its scores could credit unverified tool/compaction behavior. The original packaging backend was invalid. The new commands replace this measurement path. Legacy live run/sweep commands are disabled. Older guard, wrapper and profile generators remain for reference and are outside the automatic workflow. They are not a security boundary.

## Upstreams

[llama.cpp](https://github.com/ggml-org/llama.cpp) · [Strata](https://github.com/Niko1221/Strata) · [Basalt](https://github.com/jesdga95/basalt) · [Caldera](https://github.com/yassinsolim/caldera). Weights and engines stay outside Git. The existing 27b entry uses main with a fixed content digest. See the repository IDs and revisions in local_ai_tune/catalog.json for each model's terms.

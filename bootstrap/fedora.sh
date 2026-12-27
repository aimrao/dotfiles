#!/usr/bin/env bash

set -euo pipefail

# -------------------------------------------------------------------
# Paths
# -------------------------------------------------------------------

# bootstrap/fedora.sh -> bootstrap/ -> dotfiles/
DOTFILES="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

# Make user-installed commands available during this script.
export PATH="$HOME/.local/bin:$PATH"

# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------

log() {
    printf '\n\033[1;36m==> %s\033[0m\n' "$1"
}

link_from_dotfiles() {
    local source="$1"
    local target="$2"

    if [[ ! -e "$source" ]]; then
        echo "Missing dotfiles source: $source"
        exit 1
    fi

    mkdir -p "$(dirname "$target")"

    if [[ -L "$target" ]]; then
        local current
        current="$(readlink "$target")"

        if [[ "$current" == "$source" ]]; then
            echo "OK      $target"
            return
        fi

        rm -f "$target"

    elif [[ -e "$target" ]]; then
        local backup
        backup="${target}.backup.$(date +%Y%m%d-%H%M%S)"
        echo "BACKUP  $target -> $backup"
        mv "$target" "$backup"
    fi

    ln -s "$source" "$target"
    echo "LINK    $target -> $source"
}

# -------------------------------------------------------------------
# Safety
# -------------------------------------------------------------------

if [[ "$EUID" -eq 0 ]]; then
    echo "Do not run bootstrap.sh as root."
    echo "Run it as your normal user."
    exit 1
fi

if ! command -v dnf >/dev/null 2>&1; then
    echo "This bootstrap script expects Fedora with dnf."
    exit 1
fi

# -------------------------------------------------------------------
# System update
# -------------------------------------------------------------------

log "Updating Fedora"

sudo dnf upgrade -y

# -------------------------------------------------------------------
# RPM Fusion
# -------------------------------------------------------------------

log "Installing RPM Fusion"

if ! rpm -q rpmfusion-free-release >/dev/null 2>&1; then
    sudo dnf install -y \
        "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
fi

if ! rpm -q rpmfusion-nonfree-release >/dev/null 2>&1; then
    sudo dnf install -y \
        "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$(rpm -E %fedora).noarch.rpm"
fi

sudo dnf makecache

# -------------------------------------------------------------------
# Core packages
# -------------------------------------------------------------------

log "Installing core development and workstation packages"

sudo dnf install -y \
    git \
    curl \
    wget \
    ca-certificates \
    openssh-clients \
    zsh \
    tmux \
    fzf \
    zoxide \
    direnv \
    ripgrep \
    fd-find \
    bat \
    eza \
    jq \
    yq \
    tree \
    unzip \
    zip \
    tar \
    gzip \
    bzip2 \
    xz \
    util-linux-user \
    procps-ng \
    psmisc \
    lsof \
    pciutils \
    usbutils \
    bind-utils \
    traceroute \
    iproute \
    iputils \
    net-tools \
    htop \
    btop \
    shellcheck \
    gcc \
    gcc-c++ \
    make \
    cmake \
    ninja-build \
    pkgconf-pkg-config \
    python3 \
    python3-pip \
    python3-devel \
    uv \
    golang \
    neovim \
    alacritty \
    fontconfig \
    podman \
    podman-compose \
    git-lfs

# -------------------------------------------------------------------
# AMD / Vulkan / OpenCL
# -------------------------------------------------------------------

log "Installing AMD / Vulkan / OpenCL userspace"

sudo dnf install -y \
    mesa-dri-drivers \
    mesa-vulkan-drivers \
    vulkan-loader \
    vulkan-loader-devel \
    vulkan-tools \
    vulkan-headers \
    glslc \
    libxcrypt-compat \
    rocm-opencl \
    rocm-clinfo

# -------------------------------------------------------------------
# Multimedia
# -------------------------------------------------------------------

log "Installing full FFmpeg from RPM Fusion"

# Fedora ships ffmpeg-free (no libx264/libx265). RPM Fusion's ffmpeg is the full
# build and replaces the *-free libraries, so libavcodec-freeworld is not needed.
if rpm -q ffmpeg-free >/dev/null 2>&1; then
    sudo dnf swap -y ffmpeg-free ffmpeg --allowerasing
fi

sudo dnf install -y --allowerasing ffmpeg

log "Enabling VAAPI H.264/HEVC encode (mesa-va-drivers-freeworld)"

# Fedora's mesa VA driver has H.264/HEVC disabled; the RPM Fusion build enables them.
if ! rpm -q mesa-va-drivers-freeworld >/dev/null 2>&1; then
    if rpm -q mesa-va-drivers >/dev/null 2>&1; then
        sudo dnf swap -y mesa-va-drivers mesa-va-drivers-freeworld
    else
        sudo dnf install -y mesa-va-drivers-freeworld
    fi
fi

log "Installing multimedia / audio packages"

sudo dnf install -y \
    libva-utils \
    alsa-utils \
    pulseaudio-libs \
    pipewire \
    pipewire-alsa \
    pipewire-pulseaudio \
    wireplumber

# -------------------------------------------------------------------
# Media pipeline tooling
# -------------------------------------------------------------------

log "Installing media pipeline tooling"

# exiftool: photo/video metadata (GPS, capture time, Blackmagic Cam clips)
# osmium-tool: OpenStreetMap extracts for offline place lookup
# Noto Sans + CJK + other scripts: multilingual video text overlays
sudo dnf install -y \
    perl-Image-ExifTool \
    osmium-tool \
    google-noto-sans-fonts \
    google-noto-sans-cjk-fonts \
    google-noto-sans-arabic-fonts \
    google-noto-sans-armenian-fonts \
    google-noto-sans-bengali-fonts \
    google-noto-sans-devanagari-fonts \
    google-noto-sans-georgian-fonts \
    google-noto-sans-hebrew-fonts \
    google-noto-sans-khmer-fonts \
    google-noto-sans-lao-fonts \
    google-noto-sans-myanmar-fonts \
    google-noto-sans-sinhala-fonts \
    google-noto-sans-tamil-fonts \
    google-noto-sans-thai-fonts

# -------------------------------------------------------------------
# Flatpak / Flathub
# -------------------------------------------------------------------

log "Setting up Flatpak / Flathub"

sudo dnf install -y flatpak

if ! flatpak remote-list | awk '{print $1}' | grep -qx flathub; then
    flatpak remote-add --if-not-exists \
        flathub \
        https://dl.flathub.org/repo/flathub.flatpakrepo
fi

# -------------------------------------------------------------------
# Desktop applications
# -------------------------------------------------------------------

log "Installing desktop applications"

flatpak install -y flathub \
    com.github.wwmm.easyeffects \
    com.discordapp.Discord

# -------------------------------------------------------------------
# Starship
# -------------------------------------------------------------------

log "Installing Starship"

if ! command -v starship >/dev/null 2>&1; then
    curl -sS https://starship.rs/install.sh | sh -s -- -y
fi

# -------------------------------------------------------------------
# Zsh plugins
# -------------------------------------------------------------------

log "Installing Zsh plugins"

mkdir -p "$HOME/.zsh"

if [[ ! -d "$HOME/.zsh/zsh-autosuggestions" ]]; then
    git clone \
        https://github.com/zsh-users/zsh-autosuggestions.git \
        "$HOME/.zsh/zsh-autosuggestions"
fi

if [[ ! -d "$HOME/.zsh/zsh-syntax-highlighting" ]]; then
    git clone \
        https://github.com/zsh-users/zsh-syntax-highlighting.git \
        "$HOME/.zsh/zsh-syntax-highlighting"
fi

# -------------------------------------------------------------------
# JetBrains Mono Nerd Font
# -------------------------------------------------------------------

log "Installing JetBrains Mono Nerd Font"

FONT_DIR="$HOME/.local/share/fonts/JetBrainsMono"

mkdir -p "$FONT_DIR"

if ! fc-list | grep -qi "JetBrainsMono Nerd Font"; then
    TMP_DIR="$(mktemp -d)"

    curl -L \
        -o "$TMP_DIR/JetBrainsMono.zip" \
        https://github.com/ryanoasis/nerd-fonts/releases/latest/download/JetBrainsMono.zip

    unzip -qo \
        "$TMP_DIR/JetBrainsMono.zip" \
        -d "$FONT_DIR"

    rm -rf "$TMP_DIR"

    fc-cache -f
fi

# -------------------------------------------------------------------
# SSH
# -------------------------------------------------------------------

log "Preparing SSH"

mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"

# -------------------------------------------------------------------
# Local AI workspace
# -------------------------------------------------------------------

log "Preparing local AI workspace"

mkdir -p "$HOME/AI/models"
mkdir -p "$HOME/AI/bin"
mkdir -p "$HOME/src"
mkdir -p "$HOME/.local/bin"

# -------------------------------------------------------------------
# llama.cpp
# -------------------------------------------------------------------

log "Installing/building llama.cpp"

LLAMA_DIR="$HOME/src/llama.cpp"

if [[ ! -d "$LLAMA_DIR/.git" ]]; then
    git clone \
        https://github.com/ggml-org/llama.cpp.git \
        "$LLAMA_DIR"
else
    git -C "$LLAMA_DIR" pull --ff-only
fi

cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DGGML_VULKAN=ON

cmake --build "$LLAMA_DIR/build" \
    --config Release \
    --target llama-cli llama-server llama-bench \
    -j"$(nproc)"

ln -sfn \
    "$LLAMA_DIR/build/bin/llama-cli" \
    "$HOME/.local/bin/llama-cli"

ln -sfn \
    "$LLAMA_DIR/build/bin/llama-server" \
    "$HOME/.local/bin/llama-server"

ln -sfn \
    "$LLAMA_DIR/build/bin/llama-bench" \
    "$HOME/.local/bin/llama-bench"

# -------------------------------------------------------------------
# Claude Code
# -------------------------------------------------------------------

log "Installing Claude Code"

if ! command -v claude >/dev/null 2>&1; then
    curl -fsSL https://claude.ai/install.sh | bash
fi

hash -r

if ! command -v claude >/dev/null 2>&1; then
    echo "Claude Code installation failed."
    exit 1
fi

# -------------------------------------------------------------------
# Default shell
# -------------------------------------------------------------------

log "Configuring Zsh as the default shell"

ZSH_PATH="$(command -v zsh)"

if [[ "$SHELL" != "$ZSH_PATH" ]]; then
    if ! grep -qx "$ZSH_PATH" /etc/shells; then
        echo "$ZSH_PATH" | sudo tee -a /etc/shells >/dev/null
    fi

    chsh -s "$ZSH_PATH"
fi

# -------------------------------------------------------------------
# Git LFS
# -------------------------------------------------------------------

log "Initializing Git LFS"

git lfs install

# -------------------------------------------------------------------
# Dotfiles
# -------------------------------------------------------------------

log "Installing dotfiles"

# Shell
link_from_dotfiles \
    "$DOTFILES/zsh/.zshrc" \
    "$HOME/.zshrc"

link_from_dotfiles \
    "$DOTFILES/tmux/.tmux.conf" \
    "$HOME/.tmux.conf"

# Terminal
link_from_dotfiles \
    "$DOTFILES/starship/starship.toml" \
    "$HOME/.config/starship.toml"

link_from_dotfiles \
    "$DOTFILES/alacritty/alacritty.toml" \
    "$HOME/.config/alacritty/alacritty.toml"

# Neovim
link_from_dotfiles \
    "$DOTFILES/nvim" \
    "$HOME/.config/nvim"

# -------------------------------------------------------------------
# Local AI / Claude Code
# -------------------------------------------------------------------

log "Installing local AI and Claude Code configuration"

link_from_dotfiles "$DOTFILES/scripts/local-ai-tune" "$HOME/.local/bin/local-ai-tune"

link_from_dotfiles \
    "$DOTFILES/scripts/ai-start" \
    "$HOME/.local/bin/ai-start"

if [[ -f "$DOTFILES/scripts/ai-stop" ]]; then
    link_from_dotfiles \
        "$DOTFILES/scripts/ai-stop" \
        "$HOME/.local/bin/ai-stop"
fi

link_from_dotfiles \
    "$DOTFILES/scripts/ai-models" \
    "$HOME/.local/bin/ai-models"

link_from_dotfiles \
    "$DOTFILES/scripts/claude-local" \
    "$HOME/.local/bin/claude-local"

link_from_dotfiles \
    "$DOTFILES/claude/settings.json" \
    "$HOME/.claude/settings.json"

log "Installing local memory hook helpers"
# Keep existing local memory customizations on upgrades.
vault_hooks="$HOME/.local/share/claude-mem-vault"
mkdir -p "$vault_hooks"
for hook in export.py recall-local.py vault-context.py; do
    if [[ ! -e "$vault_hooks/$hook" ]]; then
        install -m 700 "$DOTFILES/claude/vault/$hook" "$vault_hooks/$hook"
    fi
done

log "Configuring local SearXNG and Claude Code MCP"
link_from_dotfiles "$DOTFILES/scripts/claude-memory-setup" "$HOME/.local/bin/claude-memory-setup"
if [[ ${SETUP_LOCAL_MEMORY:-0} == 1 ]]; then "$HOME/.local/bin/claude-memory-setup"; fi
link_from_dotfiles "$DOTFILES/scripts/searxng-setup" "$HOME/.local/bin/searxng-setup"
"$HOME/.local/bin/searxng-setup"

# -------------------------------------------------------------------
log "Installing DolbyLive"
bash "$DOTFILES/bootstrap/dolbylive.sh"

# Validate local AI configuration
# -------------------------------------------------------------------

QWEN_TEMPLATE="$DOTFILES/llama/templates/qwen3.6-35b-a3b-claude-code.jinja"
LLAMA_PRESETS="$DOTFILES/llama/presets.ini"

if [[ ! -f "$QWEN_TEMPLATE" ]]; then
    echo "Missing Qwen Claude Code chat template:"
    echo "  $QWEN_TEMPLATE"
    exit 1
fi

if [[ ! -f "$LLAMA_PRESETS" ]]; then
    echo "Missing llama-server model presets:"
    echo "  $LLAMA_PRESETS"
    exit 1
fi

chmod +x \
    "$DOTFILES/scripts/ai-start" \
    "$DOTFILES/scripts/ai-models" \
    "$DOTFILES/scripts/claude-local"

if [[ -f "$DOTFILES/scripts/ai-stop" ]]; then
    chmod +x "$DOTFILES/scripts/ai-stop"
fi

# -------------------------------------------------------------------
# Verification
# -------------------------------------------------------------------

log "Running verification"

echo
echo "Versions:"
echo "---------"

printf "Git:        "
git --version

printf "Zsh:        "
zsh --version

printf "tmux:       "
tmux -V

printf "Neovim:     "
nvim --version | head -n1

printf "Alacritty:  "
alacritty --version | head -n1

printf "Starship:   "
starship --version | head -n1

printf "fzf:        "
fzf --version | head -n1

printf "zoxide:     "
zoxide --version

printf "Podman:     "
podman --version

printf "Claude:     "
claude --version

printf "llama.cpp:  "
llama-cli --version 2>/dev/null || true

echo
echo "Vulkan devices:"
llama-cli --list-devices 2>/dev/null || true

echo
echo "OpenCL devices:"
if command -v clinfo >/dev/null 2>&1; then
    clinfo -l 2>/dev/null || true
else
    echo "clinfo not available"
fi

echo
echo "Media tooling:"
echo "--------------"

printf "FFmpeg:     "
ffmpeg -hide_banner -version | head -n1

printf "ExifTool:   "
exiftool -ver

printf "osmium:     "
osmium --version | head -n1

printf "uv:         "
uv --version

# Capture first: grep -q on a pipe races with pipefail.
FFMPEG_ENCODERS="$(ffmpeg -hide_banner -encoders 2>/dev/null || true)"
FFMPEG_FILTERS="$(ffmpeg -hide_banner -filters 2>/dev/null || true)"

for encoder in libx264 libx265 h264_vaapi hevc_vaapi; do
    if grep -qw "$encoder" <<<"$FFMPEG_ENCODERS"; then
        printf "OK  ffmpeg encoder %s\n" "$encoder"
    else
        printf "BAD ffmpeg encoder %s\n" "$encoder"
    fi
done

for filter in zscale libplacebo lut3d; do
    if grep -qw "$filter" <<<"$FFMPEG_FILTERS"; then
        printf "OK  ffmpeg filter  %s\n" "$filter"
    else
        printf "BAD ffmpeg filter  %s\n" "$filter"
    fi
done

# fontconfig language codes; each should be covered by a "Noto Sans" family.
NOTO_COVERED=()
NOTO_MISSING=()
for lang in en ru el vi ja ko zh-cn ar hy bn hi ka he km lo my si ta th; do
    NOTO_FAMILIES="$(fc-list ":lang=$lang" family 2>/dev/null || true)"
    if grep -qi "Noto Sans" <<<"$NOTO_FAMILIES"; then
        NOTO_COVERED+=("$lang")
    else
        NOTO_MISSING+=("$lang")
    fi
done

echo "OK  Noto Sans fonts cover: ${NOTO_COVERED[*]:-none}"
if [[ "${#NOTO_MISSING[@]}" -gt 0 ]]; then
    echo "BAD Noto Sans fonts missing: ${NOTO_MISSING[*]}"
fi

echo
echo "VAAPI encode entrypoints (expect H264 and HEVC):"
VAINFO_OUTPUT="$(vainfo 2>/dev/null || true)"
if grep -E 'VAProfile(H264|HEVC).*VAEntrypointEncSlice' <<<"$VAINFO_OUTPUT"; then
    :
else
    echo "  none (check mesa-va-drivers-freeworld and that you are on the AMD GPU session)"
fi

echo
echo "Dotfile links:"
echo "-------------"

for target in \
    "$HOME/.zshrc" \
    "$HOME/.tmux.conf" \
    "$HOME/.config/starship.toml" \
    "$HOME/.config/alacritty/alacritty.toml" \
    "$HOME/.config/nvim" \
    "$HOME/.claude/settings.json" \
    "$HOME/.local/bin/ai-start" \
    "$HOME/.local/bin/ai-stop" \
    "$HOME/.local/bin/ai-models" \
    "$HOME/.local/bin/claude-local"; do
    if [[ -L "$target" ]]; then
        printf "OK  %-40s -> %s\n" \
            "$target" \
            "$(readlink "$target")"
    else
        printf "BAD %-40s\n" "$target"
    fi
done

echo
echo "Qwen Claude Code template:"
echo "--------------------------"
echo "  $QWEN_TEMPLATE"

echo
echo "llama-server model presets:"
echo "---------------------------"
echo "  $LLAMA_PRESETS"

echo
echo "=============================================="
echo "Bootstrap completed successfully."
echo "=============================================="
echo

echo "Next steps:"
echo
echo "  1. Log out/in so the new default shell is active."
echo "  2. Start a new terminal."
echo "  3. Verify:"
echo "       claude --version"
echo "       llama-cli --list-devices"
echo "       clinfo -l"
echo "       nvim --version"
echo "       podman --version"
echo "       vainfo"
echo
echo "  4. Download the local models (resumable, skips existing files):"
echo "       ai-models"
echo
echo "  5. Start local AI:"
echo "       ai-start"
echo
echo "  6. Test local Claude Code:"
echo "       claude-local -p 'Reply with exactly: LOCAL QWEN OK'"
echo
echo "Models are not downloaded by this script; ai-models puts them under:"
echo "  $HOME/AI/models"
echo
echo "DaVinci Resolve is intentionally not installed by this script."
echo "Install Resolve separately."
echo

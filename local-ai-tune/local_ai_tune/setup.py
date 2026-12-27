"""Pinned Fedora x86_64 / gfx1201 bootstrap, under ~/.local only."""

import hashlib
import os
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

HOME = Path.home()
OPT = HOME / ".local/opt"
BIN = HOME / ".local/bin"
CONTROL = "https://github.com/Niko1221/Strata/releases/download/v0.2.44/strata-control-0.1.96-linux-x86_64.tar.gz"
CONTROL_SHA = "44ed657d2937d18c30d934616429eb80455b0022ce7f9cb01dc7719a65bfdc88"
CALDERA = "f0a0269fce36b1c707293a1b8149e52b41ac26ef"
SDK_VER = "7.10.0a20251120"


def run(*args, **kwargs):
    sp.run(args, check=True, **kwargs)


def launcher(name, body):
    dst = BIN / name
    if dst.exists() or dst.is_symlink():
        if dst.read_text() != "#!/bin/sh\n" + body + "\n":
            raise RuntimeError(f"Existing {dst} left unchanged")
        return
    dst.write_text("#!/bin/sh\n" + body + "\n")
    dst.chmod(0o755)


def strata():
    target = OPT / "strata/control"
    if not (target / "bin/strata").exists():
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "strata.tgz"
            run("curl", "-fsSL", "--retry", "4", CONTROL, "-o", f)
            if hashlib.sha256(f.read_bytes()).hexdigest() != CONTROL_SHA:
                raise ValueError("Strata checksum mismatch")
            run("tar", "xzf", f, "-C", target)
    launcher("strata", 'exec "$HOME/.local/opt/strata/control/bin/strata" "$@"')
    run(
        BIN / "strata",
        "update",
        "--backend",
        "amd",
        "--no-control",
        "--want-engine",
        "--yes",
    )


def caldera():
    src = OPT / "caldera"
    sdk = OPT / "caldera-sdk"
    if not src.exists():
        run("git", "init", "-q", src)
    if not (src / "CMakeLists.txt").exists():
        run(
            "git",
            "-C",
            src,
            "fetch",
            "--depth=1",
            "https://github.com/yassinsolim/caldera.git",
            CALDERA,
        )
        run("git", "-C", src, "checkout", "--detach", "FETCH_HEAD")
    if (
        sp.check_output(["git", "-C", src, "rev-parse", "HEAD"], text=True).strip()
        != CALDERA
    ):
        raise ValueError(f"Unexpected checkout {src}")
    if not (sdk / "bin/python").exists():
        run("uv", "venv", "--python", "3.13", sdk)
    pip = ["uv", "pip", "install", "--python", sdk / "bin/python"]
    run(*pip, "ninja", "-r", src / "requirements.txt")
    run(
        *pip,
        "--index",
        "https://rocm.nightlies.amd.com/v2/gfx120X-all/",
        "--prerelease",
        "allow",
        "rocm[devel,libraries]==" + SDK_VER,
    )
    root = Path(
        sp.check_output([sdk / "bin/rocm-sdk", "path", "--root"], text=True).strip()
    )
    lib = root / "lib/llvm/amdgcn/bitcode"
    env = dict(
        os.environ,
        ROCM_PATH=str(root),
        HIP_PATH=str(root),
        HIP_DEVICE_LIB_PATH=str(lib),
        HIP_PLATFORM="amd",
        HIP_COMPILER="clang",
        HIP_RUNTIME="rocclr",
        PATH=f"{sdk}/bin:{root}/bin:{root}/llvm/bin:" + os.environ["PATH"],
        LD_LIBRARY_PATH=str(root / "lib"),
        HIPFLAGS=f"--rocm-path={root} --rocm-device-lib-path={lib} -I{root}/include",
    )
    run(
        "cmake",
        "-S",
        src,
        "-B",
        src / "build",
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBASALT_BACKEND=HIP",
        "-DBASALT_MODELS=qwen4exp",
        "-DBASALT_HIP_ARCHES=gfx1201",
        f"-DCMAKE_PREFIX_PATH={root}",
        f"-DCMAKE_HIP_COMPILER={root}/lib/llvm/bin/clang++",
        f"-DCMAKE_HIP_COMPILER_ROCM_ROOT={root}",
        "-DBUILD_TESTING=OFF",
        env=env,
    )
    run(
        "cmake",
        "--build",
        src / "build",
        "--target",
        "basalt",
        "basalt-device",
        "-j4",
        env=env,
    )
    install_caldera()


def install_caldera():
    launcher(
        "caldera",
        '''sdk="$HOME/.local/opt/caldera-sdk"
root=$("$sdk/bin/rocm-sdk" path --root) || exit 1
export PATH="$sdk/bin:$PATH"
export LD_LIBRARY_PATH="$root/lib:${LD_LIBRARY_PATH:-}"
exec "$HOME/.local/opt/caldera/bin/basalt" "$@"''',
    )


def provision(engines):
    BIN.mkdir(parents=True, exist_ok=True)
    OPT.mkdir(parents=True, exist_ok=True)
    if engines & {"llama", "preset"} and not shutil.which("llama-server"):
        raise RuntimeError("llama-server missing. Run the Fedora dotfiles bootstrap.")
    if "strata" in engines and not shutil.which("strata"):
        strata()
    if "caldera" in engines and not shutil.which("caldera"):
        caldera()

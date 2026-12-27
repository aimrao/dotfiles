import hashlib
import shutil
import subprocess


def fetch(rec, root):
    name = rec["file"]
    dst = root / name
    tmp = dst.with_suffix(dst.suffix + ".part")
    if not dst.exists():
        if (
            shutil.disk_usage(root).free
            < rec["size"] - (tmp.stat().st_size if tmp.exists() else 0) + 5 * 1024**3
        ):
            raise ValueError("Disk space")
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--connect-timeout",
                "20",
                "--speed-limit",
                "1024",
                "--speed-time",
                "90",
                "--retry",
                "4",
                "--retry-all-errors",
                "-C",
                "-",
                "-o",
                str(tmp),
                "https://huggingface.co/"
                + rec["repo"]
                + "/resolve/"
                + rec["rev"]
                + "/"
                + name,
            ],
            check=True,
        )
    path = dst if dst.exists() else tmp
    if path.stat().st_size != rec["size"]:
        raise ValueError(name + " size mismatch")
    h = hashlib.sha256()
    with path.open("rb") as src:
        for b in iter(lambda: src.read(4194304), b""):
            h.update(b)
    if h.hexdigest() != rec["sha"]:
        raise ValueError(name + " checksum mismatch")
    if path == tmp:
        tmp.rename(dst)
    print("Verified", name, flush=True)

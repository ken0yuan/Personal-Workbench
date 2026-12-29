"""Build inputs. No pip install, host Python packages or previous releases."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
HOSTS = {"www.python.org", "files.pythonhosted.org", "github.com", "api.nuget.org"}


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def relative(name):
    parts = name.split("/")
    if "\\" in name or ":" in name or any(
        not p or p.endswith((".", " ")) or p.startswith("-") for p in parts
    ):
        raise ValueError(f"Unsafe package path: {name}")
    return Path(*parts)


def lock():
    specs = json.loads((HERE / "dependencies.lock.json").read_bytes())
    files = set()
    targets = set()
    for spec in specs:
        name = spec["file"]
        url = urllib.parse.urlsplit(spec["url"])
        if (url.scheme != "https" or url.netloc not in HOSTS or relative(name).name != name
                or name.casefold() in files or spec["target"] not in
                {"sdk", "core/runtime", "core/runtime/Lib/site-packages"}):
            raise ValueError(f"Invalid build dependency: {name}")
        files.add(name.casefold())
        for member in spec["members"]:
            key = (spec["target"] + "/" + relative(member).as_posix()).casefold()
            if key in targets:
                raise ValueError(f"Duplicate dependency target: {key}")
            targets.add(key)
    return specs


def verify(path, spec):
    if (path.is_symlink() or not path.is_file() or path.stat().st_size != spec["bytes"]
            or digest(path) != spec["sha256"]):
        raise ValueError(f"Size or SHA-256 mismatch: {path}")


def obtain(cache, spec, offline):
    path = cache / spec["file"]
    if path.exists():
        verify(path, spec)
        return path
    if offline:
        raise FileNotFoundError(f"Missing offline dependency: {path}")
    cache.mkdir(parents=True, exist_ok=True)
    print("Downloading", path.name, flush=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        candidate = Path(tmp) / "download"
        with urllib.request.urlopen(spec["url"], timeout=90) as response, candidate.open("xb") as out:
            if urllib.parse.urlsplit(response.geturl()).scheme != "https":
                raise ValueError("Dependency redirected to an insecure transport")
            left = spec["bytes"]
            while data := response.read(min(1024 * 1024, left + 1)):
                left -= len(data)
                if left < 0:
                    raise ValueError(f"Unexpected download size: {path.name}")
                out.write(data)
        verify(candidate, spec)
        candidate.rename(path)
    return path


def prepare(cache, offline):
    archives = [(spec, obtain(cache, spec, offline)) for spec in lock()]
    print(f"Verified {len(archives)} archives in {cache}", flush=True)
    return archives


def unpack(archives, sdk, bundle):
    for spec, archive in archives:
        verify(archive, spec)
        dest = sdk if spec["target"] == "sdk" else bundle / spec["target"]
        dest.mkdir(parents=True, exist_ok=True)
        if archive.suffix == ".7z":
            tar = Path(os.environ["SystemRoot"]) / "System32/tar.exe"
            subprocess.run([tar, "-xf", archive, "-C", dest, *spec["members"]], check=True)
            for name in spec["members"]:
                path = dest / relative(name)
                if not path.is_file() or not path.resolve().is_relative_to(dest):
                    raise ValueError(f"Invalid SDK member: {name}")
        else:
            with zipfile.ZipFile(archive) as package:
                for name in spec["members"]:
                    path = dest / relative(name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with package.open(name) as src, path.open("xb") as out:
                        shutil.copyfileobj(src, out)

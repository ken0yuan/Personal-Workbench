"""Assemble the explicit shipping layout and build the installer's LZMA resource."""
import hashlib
import io
import json
import lzma
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from dependencies import HERE, digest, relative

ROOT = HERE.parents[1]
VERSION = "1.14.0"
PLUGIN = "marketplace/plugins/personal-workbench"
SKILL = "core/skills/personal-workbench"
# Reserve room for the longer plugin name in the .NET Framework installer's 248-unit path limit.
MAX_DEST = 130
TEXT = {".md", ".js", ".py", ".cs", ".html", ".svg", ".json", ".cmd", ".css"}
BLOCKED = {".log", ".ini", ".pfx", ".pem", ".key", ".sqlite", ".db", ".cer", ".pyc", ".env"}


def include(src, dest):
    if src.is_symlink() or not src.is_file() or not src.resolve().is_relative_to(ROOT):
        raise ValueError(f"Unsafe source file: {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as source, dest.open("xb") as target:
        shutil.copyfileobj(source, target)


def copy_files(bundle, sdk):
    layout = json.loads((HERE / "layout.json").read_bytes())
    for name, value in layout["pinned"].items():
        if digest(ROOT / relative(name)) != value:
            raise ValueError(f"Changed prebuilt component: {name}")
    for name, source in layout["files"].items():
        include(ROOT / relative(source), bundle / relative(name))
    for name in ("LICENSE.txt", "NOTICE.txt"):
        include(sdk / name, bundle / "core/WebView2" / name)

    # Omit source-tree instructions from the installed guide and point to its local plugin.
    first, rest = (ROOT / "README.md").read_text("utf-8").split("<!-- repo:start -->\n")
    _, last = rest.split("<!-- repo:end -->\n")
    guide = (first + last).replace("(plugins/personal-workbench/NETWORK.md)", "(marketplace/plugins/personal-workbench/NETWORK.md)")
    (bundle / "README.md").write_bytes(guide.replace("\n", "\r\n").encode("utf-8"))
    subprocess.run([sys.executable, "-I", "-B", HERE / "preview.py", bundle / "体验新手引导.html"], check=True)


def validate(bundle, *, installed=False):
    plugin, skill = bundle / PLUGIN, bundle / SKILL
    for client in ("claude", "codex"):
        cfg = json.loads((plugin / f".{client}-plugin/plugin.json").read_bytes())
        if cfg["name"] != "personal-workbench" or cfg["version"] != VERSION:
            raise ValueError(f"Wrong {client} plugin name or version")
    link = plugin / "core.path"
    if installed:
        if link.read_text("utf-8") != str(bundle / "core"):
            raise ValueError("The extracted plugin does not point to the shared workbench")
    elif link.exists():
        raise ValueError("The installer must not contain a machine-specific core.path")
    if sum(p.stat().st_size for p in plugin.rglob("*") if p.is_file() and p != link) >= 16384:
        raise ValueError("Unexpected content in the lightweight plugin")
    if digest(skill / "PersonalWorkbench.Selective.exe") not in (skill / "PersonalWorkbench.Login.cs").read_text("utf-8"):
        raise ValueError("Login helper and company engine do not match")
    view = (skill / "PersonalWorkbench.View.dll").read_bytes()
    if b"gp_open" not in view or b"test_capture" in view or b"test_script" in view:
        raise ValueError("Unexpected WebView2 adapter exports")


def check_file(bundle, path, data):
    name = path.relative_to(bundle).as_posix()
    if MAX_DEST + 1 + len(name.encode("utf-16-le")) // 2 > 248:
        raise ValueError(f"Installer path budget exceeded: {name}")
    if (path.is_symlink() or not path.resolve().is_relative_to(bundle) or path.suffix.lower() in BLOCKED
            or any(s in name.lower() for s in ("__pycache__", "/tools/", "webengine"))
            or path.name.lower() in {"gc.exe", "gh.exe", "gitcode.exe", "flclash.exe"}):
        raise ValueError(f"Unexpected file in payload: {name}")
    if not path.is_relative_to(bundle / "core/runtime") and path.suffix in TEXT:
        text = data.decode("utf-8")
        if re.search(r"(?i)\b(?:ghp_|gho_|github_pat_|sk-proj-|gitee_pat_)[a-z0-9_-]{14,}"
                     r"|[a-z]:[\\/]+users[\\/]+[^\\/\s]+[\\/]|BEGIN [A-Z ]*PRIVATE KEY-----", text):
            raise ValueError(f"Possible personal configuration in {name}")
        if path.suffix == ".py":
            compile(text, name, "exec")
        elif path.suffix == ".json":
            json.loads(text)
        elif path.suffix == ".js" and shutil.which("node.exe"):
            subprocess.run(["node.exe", "--check", path], check=True)


def pack(bundle, resource):
    validate(bundle)
    entries = (p for p in bundle.rglob("*") if p.is_file())
    manifest = {}
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for path in sorted(entries, key=lambda p: (p.suffix, p.name, p.as_posix())):
            name = path.relative_to(bundle).as_posix()
            data = path.read_bytes()
            check_file(bundle, path, data)
            archive.writestr(ZipInfo(name, date_time=(2026, 12, 28, 0, 0, 0)), data)
            manifest[name] = hashlib.sha256(data).hexdigest()
    raw = stream.getvalue()
    print(f"Compressing {len(manifest)} files ({len(raw):,} bytes)", flush=True)
    # The C# decoder reads five property bytes then a raw LZMA1 stream.
    size = 1 << 25
    filters = [dict(id=lzma.FILTER_LZMA1, preset=6, dict_size=size, lc=3, lp=0, pb=2)]
    compressed = lzma.compress(raw, format=lzma.FORMAT_RAW, filters=filters)
    resource.write_bytes(b"\x5d" + size.to_bytes(4, "little") + compressed)
    return manifest, len(raw)

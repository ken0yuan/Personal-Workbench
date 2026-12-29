"""Discover existing Windows CLIs first. Downloads are explicit, pinned and per-user."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError, URLError
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[2]
LOCAL = Path(os.environ["LOCALAPPDATA"])
TOOLS = LOCAL / "GitPulse" / "Tools"


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    digest: str
    member: str
    executable_hash: str

    @property
    def file(self):
        return Path(self.member).name


RELEASES = {
    "GitCode": Release("0.19.0",
        "https://github.com/atomgit-cli/cli/releases/download/v0.19.0/gc_0.19.0_windows_amd64.zip",
        4900880, "3bcb1ad0f44299aedeed994bfa3985a268b40feb11bd77cbc07d5f8106ce7bf9",
        "gc.exe", "1747d9b4914c2332665561cd8a805ab0d25502bc332ceaeda02da967054807f1"),
    "GitHub": Release("2.108.0",
        "https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_windows_amd64.zip",
        15420133, "fbf16c540c4c167fd0b55da15e52cd62ee47a36bdb54e3092583699eff301ef7",
        "bin/gh.exe", "0f91a3524706cd8dd4842ba269d972952683e5380dbf73c86330195e7a6e8cab")
}
NAMES = {"GitCode": ("gitcode.exe", "gc.exe"), "GitHub": ("gh.exe",)}


def is_program(path, names):
    if not path:
        return False
    try:
        p = Path(path)
        return (p.is_absolute() and not str(p).startswith("\\\\") and
                p.name.lower() in names and p.is_file())
    except (OSError, ValueError, TypeError):
        return False


def installed_paths(names, directories):
    """Only named local files in PATH, standard locations or Windows App Paths."""
    for folder in os.get_exec_path():
        folder = folder.strip('"')
        if folder and Path(folder).is_absolute() and not folder.startswith("\\\\"):
            for name in names:
                yield Path(folder) / name
    for key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(key)
        if not base:
            continue
        root = Path(base)
        if key == "LOCALAPPDATA":
            for name in names:
                yield root / "Microsoft" / "WinGet" / "Links" / name
            root = root / "Programs"
        for directory in directories:
            for name in names:
                yield root / directory / name
    try:
        import winreg
    except ImportError:
        return
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for name in names:
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + name) as k:
                    value = winreg.QueryValue(k, None)
                if isinstance(value, str) and value:
                    yield Path(os.path.expandvars(value.strip('"')))
            except OSError:
                pass


def managed(site):
    release = RELEASES[site]
    return TOOLS / site / release.version / release.file


def candidates(site, saved=""):
    if saved:
        yield Path(saved), "saved"
    dirs = ("GitHub CLI",) if site == "GitHub" else ("GitCode CLI", "GitCode", "AtomGit CLI")
    for path in installed_paths(NAMES[site], dirs):
        yield path, "local"
    for name in NAMES[site]:
        for d in ("go/bin", "scoop/shims", ".local/bin"):
            yield Path.home() / d / name, "local"
    # Previous local installations can supply a compatible portable executable.
    old = "tools/github/gh.exe" if site == "GitHub" else "tools/gc.exe"
    yield ROOT / old, "previous"
    yield LOCAL / "Programs/GitPulse/1.11.0/plugins/gitpulse" / old, "previous"
    yield managed(site), "managed"


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def version(site, path):
    """A different program named gc.exe must not receive API or login requests."""
    if not is_program(path, NAMES[site]):
        return ""
    env = {k:v for k,v in os.environ.items()
           if k.upper() not in ("GH_TOKEN","GITHUB_TOKEN","GC_TOKEN","GITCODE_TOKEN","GH_ENTERPRISE_TOKEN","GITHUB_ENTERPRISE_TOKEN")}
    env.update(GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", NO_COLOR="1")
    try:
        run = subprocess.run([str(path), "--version" if site == "GitHub" else "version"],
            env=env, cwd=str(ROOT), stdin=subprocess.DEVNULL, capture_output=True,
            timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return ""
    if run.returncode:
        return ""
    tag = "gh" if site == "GitHub" else "(?:gc|gitcode)"
    result = (run.stdout + b"\n" + run.stderr).decode("utf8","replace")[:4096]
    match = re.search(r"(?im)^\s*" + tag + r"(?:\s+cli)?(?:\s+version)?\s+v?(\d+\.\d+(?:\.\d+)?)\b", result)
    return match.group(1) if match else ""


def inspect_candidate(site, path, origin):
    p = Path(path)
    try:
        if p.resolve().is_relative_to(TOOLS.resolve()):
            if p != managed(site) or p.is_symlink() or p.resolve() != p:
                return None
            origin = "managed"
        if origin in ("managed", "previous") and file_hash(p) != RELEASES[site].executable_hash:
            return None
        found = version(site, p)
        if found:
            return {"path":str(p), "version":found, "origin":origin}
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def discover(site, saved="", cancel=None):
    seen = set()
    invalid = False
    for path, source in candidates(site, saved):
        if cancel and cancel.is_set():
            raise InstallError("cancelled")
        if path in seen or not is_program(path, NAMES[site]):
            continue
        seen.add(path)
        info = inspect_candidate(site, path, source)
        if info:
            return info
        invalid = True
    return {"path":"", "issue":"incompatible" if invalid else "missing"}


class InstallError(Exception):
    pass


def trusted(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc.lower() in (
        "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted(newurl):
            raise InstallError("integrity")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    if not trusted(url):
        raise InstallError("integrity")
    request = Request(url, headers={"User-Agent":"PersonalWorkbench/1.14", "Accept":"application/octet-stream"})
    return build_opener(ReleaseRedirect).open(request, timeout=25)


def install(site, saved, cancel, progress):
    """Re-check at click time. No installer, elevation, system PATH or login writes."""
    def check():
        if cancel.is_set():
            raise InstallError("cancelled")

    release = RELEASES[site]
    existing = discover(site, saved, cancel)
    if existing["path"]:
        return existing
    check()
    target = managed(site)
    folder = target.parent
    try:
        if not folder.is_absolute() or folder.resolve() != folder:
            raise InstallError("storage")
        folder.mkdir(parents=True, exist_ok=True)
        if folder.resolve() != folder or target.is_symlink():
            raise InstallError("storage")
        with tempfile.TemporaryDirectory(prefix="fetch-",dir=folder) as scratch:
            tmp = Path(scratch)
            archive = tmp / "release.zip"
            digest = hashlib.sha256()
            received = 0
            percent = 0
            progress(0)
            check()
            try:
                with fetch(release.url) as reply, archive.open("xb") as out:
                    if reply.status != 200 or not trusted(reply.geturl()):
                        raise InstallError("integrity")
                    while True:
                        check()
                        block = reply.read(64 * 1024)
                        if not block:
                            break
                        received += len(block)
                        if received > release.size:
                            raise InstallError("integrity")
                        digest.update(block)
                        out.write(block)
                        value = min(99,received * 100 // release.size)
                        if value > percent:
                            progress(value)
                            percent = value
            except (URLError, TimeoutError, ConnectionError) as ex:
                raise InstallError("network") from ex
            check()
            if received != release.size or digest.hexdigest() != release.digest:
                raise InstallError("integrity")
            progress(100)
            exe = tmp / release.file
            license_file = tmp / "LICENSE"
            with ZipFile(archive) as z:
                for entry, path in ((release.member,exe),("LICENSE",license_file)):
                    path.write_bytes(z.read(entry))
            if file_hash(exe) != release.executable_hash or version(site, exe) != release.version:
                raise InstallError("integrity")
            check()
            if folder.resolve() != folder or target.is_symlink() or (folder/"LICENSE").is_symlink():
                raise InstallError("storage")
            os.replace(license_file, folder / "LICENSE")
            os.replace(exe, target)
        return {"path":str(target), "version":release.version, "origin":"managed"}
    except (KeyError, BadZipFile) as ex:
        raise InstallError("integrity") from ex
    except OSError as ex:
        raise InstallError("storage") from ex

"""Build and verify the Windows x64 installer without modifying client registrations."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import HERE, ROOT, PLUGIN, SKILL, VERSION, MAX_DEST, copy_files, pack, validate
from dependencies import digest, prepare, unpack


def build_view(work):
    env = dict(os.environ, GP_WORK=str(work), GP_SOURCE=str(HERE), GP_VCVARS="")
    if not (shutil.which("cl.exe") and os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64"):
        vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if not vswhere.is_file():
            raise FileNotFoundError("Run in an x64 MSVC developer shell or install Visual Studio Build Tools")
        install = subprocess.check_output(
            [vswhere, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
             "-property", "installationPath", "-utf8"], encoding="utf-8").strip()
        vcvars = Path(install) / "VC/Auxiliary/Build/vcvars64.bat"
        if not install or not vcvars.is_file():
            raise FileNotFoundError("Install the x64 MSVC toolchain and a Windows SDK")
        env["GP_VCVARS"] = str(vcvars)
    subprocess.run([os.environ["ComSpec"], "/d", "/c", "build-view.cmd"], cwd=HERE, env=env, check=True)


def compile_cs(work, target, sources, *, console=False, flags=(), references="System.Core.dll"):
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    options = ["/nologo", "/utf8output", "/platform:x64", "/optimize+", "/codepage:65001",
               "/target:exe" if console else "/target:winexe", f"/reference:{references}"]
    if not console:
        options.append(f"/win32icon:{HERE / 'launcher.ico'}")
    subprocess.run([compiler, *options, *flags, f"/out:{target}", *sources], cwd=work, check=True)


def wizard(work, target, installer, *, manager=False):
    flags = [f"/win32manifest:{HERE / 'app.manifest'}"]
    sources = [installer, HERE / "Wizard.cs", HERE / "Clients.cs"]
    if manager:
        flags.append("/define:MANAGER")
    else:
        flags.append("/resource:payload.lzma,PersonalWorkbench.lzma")
        decoder = sorted((work / "sdk/CS/7zip").rglob("*.cs"))
        if len(decoder) != 7:
            raise ValueError("Incomplete LZMA decoder")
        sources.extend(decoder)
    compile_cs(work, target, sources, flags=flags,
               references="System.Windows.Forms.dll,System.Drawing.dll,System.IO.Compression.dll,"
                          "System.Core.dll,System.Web.Extensions.dll")


def build(work, archives):
    bundle, sdk = work / "bundle", work / "sdk"
    unpack(archives, sdk, bundle)
    copy_files(bundle, sdk)
    print("Building WebView2 adapter, plugin manager and launchers", flush=True)
    build_view(work)
    # Compile the native sign-in dialog from the same source we ship.
    compile_cs(work, bundle / SKILL / "PersonalWorkbench.Login.exe",
               [bundle / SKILL / "PersonalWorkbench.Login.cs"],
               references="System.Windows.Forms.dll,System.Drawing.dll,System.Core.dll,System.Web.Extensions.dll")
    wizard(work, bundle / "PersonalWorkbench.Plugins.exe", HERE / "Installer.cs", manager=True)
    compile_cs(work, bundle / PLUGIN / "PersonalWorkbench.Link.exe", [HERE / "Link.cs"], console=True)
    compile_cs(work, bundle / "PersonalWorkbench.exe", [HERE / "Launcher.cs"], references="System.Windows.Forms.dll")

    payload = work / "payload.lzma"
    manifest, length = pack(bundle, payload)
    generated = work / "Setup.g.cs"
    source = (HERE / "Installer.cs").read_text("utf-8")
    generated.write_text(source.replace("@DIGEST@", digest(payload)).replace("@UNPACKED@", str(length))
                          .replace("@MAX_DEST@", str(MAX_DEST)), "utf-8")
    setup = work / f"Personal-Workbench-Setup-{VERSION}-x64.exe"
    wizard(work, setup, generated)
    return setup, manifest


def emit(setup, manifest, output):
    output.mkdir(parents=True, exist_ok=True)
    dest = output / "Personal-Workbench"
    subprocess.run([setup, "--extract", dest], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    link = dest / PLUGIN / "core.path"
    validate(dest, installed=True)
    actual = {p.relative_to(dest).as_posix(): digest(p) for p in dest.rglob("*") if p.is_file() and p != link}
    if actual != manifest:
        raise ValueError("Extracted files do not match the staged payload")
    exe = output / setup.name
    with setup.open("rb") as src, exe.open("xb") as out:
        shutil.copyfileobj(src, out)
    sha = digest(exe)
    if sha != digest(setup):
        raise ValueError("Installer copy failed")
    exe.with_suffix(".sha256").write_text(f"{sha}  {exe.name}\n", "ascii")
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"Verified {len(actual)} extracted files and core.path\n{exe}\nSHA-256 {sha}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".build/downloads")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--download-only", action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 11) or sys.platform != "win32" or sys.maxsize <= 2**32:
        parser.error("Use Windows x64 with 64-bit Python 3.11 or newer")
    output = args.output.resolve()
    if not args.download_only:
        dest = str(output / "Personal-Workbench")
        if len(dest.encode("utf-16-le")) // 2 > MAX_DEST or str(output).startswith("\\\\"):
            parser.error(f"Choose a shorter local -Output path (at most {MAX_DEST} characters including Personal-Workbench)")
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            parser.error("Output must be a new or empty directory. Specify another -Output to keep existing files.")
    archives = prepare(args.cache.resolve(), args.offline)
    if not args.download_only:
        temp = ROOT / ".build"
        temp.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp) as work:
            setup, manifest = build(Path(work), archives)
            emit(setup, manifest, output)


if __name__ == "__main__":
    main()

"""Offline checks for the extracted Windows installer. Does not register a plugin or open a window."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging/windows"))
from bundle import PLUGIN, VERSION, validate
from dependencies import digest

# Run this part with the packaged Python, using a fresh fake home. Never open a real vault.
CHECK_SETTINGS = r"""
import hashlib, json, os
from pathlib import Path
import cli_tools, cloud_gpu, company, container_access, lines, webview

home = Path(os.environ["USERPROFILE"])
local = home / "GitPulse"
assert cli_tools.TOOLS == local / "Tools"
assert webview.PROFILE == local / "WebView2"
assert webview.ADAPTER.is_file()
assert lines.HELPER.is_file() and company.ENGINE.is_file()

def save(path, data):
    assert path.resolve().is_relative_to(home.resolve())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), "utf-8")

common = dict(id="1"*32, gateway="example.invalid", port=443, pin="", protocol="Auto", client="10.0.0.2")
corp = dict(common, name="corp-0123456789ab", dns=[], label="Example", mode="internet")
save(local / "Company" / corp["name"] / "profile.json", corp)
assert company.read(corp["name"])[0] == corp
target = hashlib.sha256(("example.invalid\n443\n\n"+"1"*32).encode()).hexdigest()
assert company.vault_key(corp) == "GitPulse Company/"+corp["name"]+"/"+target

server = home / "UniVPN Desktop 2/profiles/demo"
save(server / "profile.json", dict(common, name="demo", targets=["10.1.2.3"]))
save(server / "gitpulse.json", dict(vpnAlias="demo-vpn", label="Demo", hosts=[dict(address="10.1.2.3", user="demo")]))
_, meta = lines.read("demo")
assert (meta["vpnAlias"], meta["hosts"][0]["user"]) == ("demo-vpn", "demo")

hosts = [dict(host="example.invalid", port=22, user="example", kind=kind, hostkey="ssh-ed25519 AAAA")
         for kind in ("GPU", "NPU")]
save(local / "cloud-gpu.json", hosts)
for item in hosts:
    key = cloud_gpu.key(item)
    assert cloud_gpu.records()[key] == item
    assert cloud_gpu.target(key) == "GitPulse/AutoDL/"+key
entry = dict(alias="example", container="demo", marker="a"*32, cid="b"*64, shell="/bin/sh",
             admin="example", user="demo", directory="/", host="example.invalid", port=22)
save(home / ".ssh/gitpulse" / entry["marker"] / "entry.json", entry)
assert container_access.records()[entry["marker"]] == entry
"""


class WindowsRelease(unittest.TestCase):
    def test_installer_and_payload(self):
        self.assertEqual(setup.with_suffix(".sha256").read_text("ascii").strip(), digest(setup) + "  " + setup.name)
        validate(app, installed=True)
        actual = {p.relative_to(app).as_posix(): digest(p) for p in app.rglob("*")
                  if p.is_file() and p != plugin / "core.path"}
        self.assertEqual(actual, json.loads((dist / "manifest.json").read_bytes()))
        if VERSION == "1.14.0":
            legacy = json.loads((ROOT / "tests/fixtures/windows-1.13.0.json").read_bytes())["files"]
            renamed = {key.replace("GitPulse.", "PersonalWorkbench.").replace("gitpulse", "personal-workbench")
                       for key in legacy}
            self.assertEqual(set(actual), renamed)
            for name in ("wintun.dll", "container_access.py", "container_host.py", "cloud_gpu.py"):
                self.assertEqual(actual["core/skills/personal-workbench/" + name], legacy["core/skills/gitpulse/" + name])

    def test_refuses_used_directory(self):
        with tempfile.TemporaryDirectory(dir=dist) as tmp:
            marker = Path(tmp) / "keep"
            marker.write_bytes(b"existing")
            result = subprocess.run([setup, "--extract", tmp], timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(list(Path(tmp).iterdir()), [marker])
            self.assertEqual(marker.read_bytes(), b"existing")

    def test_upgrade_settings(self):
        with tempfile.TemporaryDirectory(dir=dist) as tmp:
            env = dict(os.environ, USERPROFILE=tmp, LOCALAPPDATA=tmp, APPDATA=tmp, HOME=tmp)
            subprocess.run([app / "core/runtime/python.exe", "-I", "-B", "-X", "utf8", "-c", CHECK_SETTINGS],
                           cwd=tmp, env=env, timeout=30, check=True, creationflags=subprocess.CREATE_NO_WINDOW)

    def test_mcp_entry_points(self):
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
             "clientInfo": {"name": "smoke", "version": "1"}, "capabilities": {}}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
        ]
        data = b"".join(json.dumps(dict(msg, jsonrpc="2.0")).encode() + b"\n" for msg in requests)
        for source in (".codex-plugin/network.mcp.json", ".mcp.json"):
            with self.subTest(manifest=source):
                servers = json.loads((plugin / source).read_bytes())["mcpServers"]
                cfg = servers["personal-workbench-network"]
                args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin)) for a in cfg["args"]]
                result = subprocess.run([cfg["command"], *args], input=data, capture_output=True, cwd=plugin,
                                        timeout=30, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
                init, tools = [json.loads(row)["result"] for row in result.stdout.splitlines()]
                self.assertEqual(init["serverInfo"], {"name": "personal-workbench-network", "version": VERSION})
                self.assertEqual({tool["name"] for tool in tools["tools"]},
                                 {"open_personal_workbench", "network_list", "network_open", "network_login",
                                  "network_check", "network_close"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", nargs="?", type=Path, default=ROOT / "dist")
    dist = parser.parse_args().dist.resolve()
    app = dist / "Personal-Workbench"
    setup = dist / f"Personal-Workbench-Setup-{VERSION}-x64.exe"
    plugin = app / PLUGIN
    unittest.main(argv=[sys.argv[0]], verbosity=2)

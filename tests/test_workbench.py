"""Check the two plugin entry points and the source-to-bundle mapping without a Windows SDK."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WIN = ROOT / "packaging/windows"
sys.path.insert(0, str(WIN))
import bundle
import dependencies

NAME = "personal-workbench"
MARKET = NAME + "-local"
PLUGIN = ROOT / "plugins" / NAME
SKILL = PLUGIN / "skills" / NAME


def read(path):
    return json.loads(path.read_bytes())


class Workbench(unittest.TestCase):
    def test_marketplaces(self):
        for client, name in (("codex", ".agents/plugins"), ("claude", ".claude-plugin")):
            with self.subTest(client=client):
                market = read(ROOT / name / "marketplace.json")
                self.assertEqual(market["name"], MARKET)
                entry, = market["plugins"]
                self.assertEqual(entry["name"], NAME)
                source = entry["source"]
                if client == "codex":
                    source = source["path"]
                else:
                    self.assertEqual(entry["version"], bundle.VERSION)
                self.assertEqual(ROOT / source, PLUGIN)
                cfg = read(PLUGIN / f".{client}-plugin/plugin.json")
                self.assertEqual((cfg["name"], cfg["version"]), (NAME, bundle.VERSION))
                if client == "codex":
                    self.assertEqual(cfg["interface"]["displayName"], "Personal Workbench")
                mcp = read(PLUGIN / cfg.get("mcpServers", ".mcp.json"))["mcpServers"]
                self.assertEqual(list(mcp), [NAME + "-network"])
                command = mcp[NAME + "-network"]
                self.assertEqual(command["args"][-1], "serve")
                launch = command["args"][-2].replace("${CLAUDE_PLUGIN_ROOT}", ".").replace("\\", "/")
                self.assertEqual(PLUGIN / launch, SKILL / "network.cmd")
                self.assertTrue((PLUGIN / launch).is_file())

    def test_ui_and_invocations(self):
        for name in ("$personal-workbench", "/personal-workbench:personal-workbench"):
            self.assertIn(name, (WIN / "Clients.cs").read_text("utf-8"))
            self.assertIn(name, (ROOT / "README.md").read_text("utf-8"))
        guide = (SKILL / "SKILL.md").read_text("utf-8")
        self.assertIn("\nname: " + NAME + "\n", guide)
        self.assertIn("open_personal_workbench", guide)
        self.assertIn("<title>Personal Workbench</title>", (SKILL / "index.html").read_text("utf-8"))
        for source in ("Installer.cs", "Launcher.cs", "Link.cs", "Wizard.cs", "app.manifest"):
            self.assertIn(bundle.VERSION, (WIN / source).read_text("utf-8"))
        api = ast.parse((SKILL / "network_api.py").read_text("utf-8"))
        version, = [node.value.value for node in api.body if isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", None) == "VERSION"]
        self.assertEqual(version, bundle.VERSION)

    def test_packaging_inputs(self):
        layout = read(WIN / "layout.json")
        for target, source in layout["files"].items():
            path = ROOT / dependencies.relative(source)
            self.assertTrue(path.is_file(), source)
            self.assertLessEqual(bundle.MAX_DEST + 1 + len(target.encode("utf-16-le")) // 2, 248)
            self.assertNotIn("gitpulse", target.lower())
        for source, sha in layout["pinned"].items():
            self.assertEqual(dependencies.digest(ROOT / source), sha, source)
        self.assertEqual(bundle.SKILL, f"core/skills/{NAME}")
        self.assertEqual(bundle.PLUGIN, f"marketplace/plugins/{NAME}")
        self.assertTrue(dependencies.lock())

    def test_engine_source(self):
        engine = PLUGIN / "company-engine"
        sources = {p.relative_to(engine / "source").as_posix(): p.read_bytes()
                   for p in (engine / "source").rglob("*") if p.is_file()}
        with zipfile.ZipFile(engine / "source.zip") as archive:
            files = {item.filename: archive.read(item) for item in archive.infolist() if not item.is_dir()}
        self.assertTrue(sources)
        self.assertEqual(set(files), set(sources))
        for name in sources:
            self.assertEqual(files[name], sources[name], name)
        binary = SKILL / "PersonalWorkbench.Selective.exe"
        self.assertIn(hashlib.sha256(binary.read_bytes()).hexdigest(),
                      (SKILL / "PersonalWorkbench.Login.cs").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()

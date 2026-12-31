#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common/pending/settings"))
import update_inventory as inv


class InventoryTests(unittest.TestCase):
    def test_version_and_metadata(self):
        for value in (None, "", 3, "1\n", "x", "1" * 81, "1; sudo"):
            self.assertIsNone(inv.version(value))
        self.assertEqual(inv.version("1:0.9.3-1ubuntu1"), "1:0.9.3-1ubuntu1")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "package.json").write_text('{"name":"faceboard","version":"1.0.9"}')
            node = root / "node_modules" / "faceboard-ui"
            node.mkdir(parents=True)
            (node / "package.json").write_text('{"name":"faceboard-ui","version":"1.0.3"}')
            self.assertEqual(inv.installed_package("faceboard", root), "1.0.9")
            self.assertEqual(inv.installed_package("faceboard-ui", root), "1.0.3")
            self.assertIsNone(inv.installed_package("faceboard-muse", root))
            self.assertIsNone(inv.installed_package("faceboard", None))
            (node / "package.json").write_text("null")
            self.assertIsNone(inv.installed_package("faceboard-ui", root))
        self.assertIsNotNone(inv.installed_package("faceboard-setup", None))

    def test_hoisted_install(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/"node_modules"/"faceboard"
            root.mkdir(parents=True)
            other=root.parent/"board-json"
            other.mkdir()
            (other/"package.json").write_text('{"name":"board-json","version":"1.0.1"}')
            self.assertEqual(inv.installed_package("board-json", root), "1.0.1")

    def test_read_only_commands_and_timeout(self):
        with patch.object(inv.shutil,"which",return_value=None),patch.object(inv.Path,"is_file",return_value=False),patch.object(inv.subprocess, "run", return_value=subprocess.CompletedProcess([],0,"data")) as run:
            self.assertEqual(inv.command(["mise","current","node"]), "data")
            self.assertEqual(run.call_args.args[0], ["mise","current","node"])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        for exc in (OSError(), subprocess.TimeoutExpired("apt", 1), UnicodeError()):
            with patch.object(inv.subprocess, "run", side_effect=exc):
                self.assertIsNone(inv.command(["apt-cache","policy","labwc"]))
        with patch.object(inv.subprocess, "run", return_value=subprocess.CompletedProcess([],1,"private")):
            self.assertIsNone(inv.command(["mise","current","node"]))

    def test_mise_in_user_systemd_without_path(self):
        with tempfile.TemporaryDirectory() as td:
            local=Path(td)/".local/bin/mise"
            local.parent.mkdir(parents=True);local.write_text("");local.chmod(0o700)
            with patch.object(inv.Path,"home",return_value=Path(td)),patch.object(inv.shutil,"which",return_value=None),patch.object(inv.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"24.24.0")) as run:
                self.assertEqual(inv.mise_current("node"),"24.24.0")
                self.assertEqual(run.call_args.args[0],[str(local),"current","node"])
        with patch.object(inv.shutil,"which",return_value="/trusted/mise"),patch.object(inv.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"24.24.0")) as run:
            self.assertEqual(inv.mise_current("node"),"24.24.0")
            self.assertEqual(run.call_args.args[0][0],"/trusted/mise")

    def test_npm_registry_is_allowlisted_and_bounded(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"name":"faceboard","version":"1.1.0"}'
        with patch.object(inv.urllib.request, "urlopen", return_value=response) as fetch:
            self.assertEqual(inv.npm_latest("faceboard"), "1.1.0")
            self.assertEqual(fetch.call_args.args[0].full_url, "https://registry.npmjs.org/faceboard/latest")
            self.assertIsNone(inv.npm_latest("https://other.example"))
            fetch.assert_called_once()
            for raw in (b"bad json", b"null", b'{"name":"wrong","version":"1.0.0"}',b"x"*262145):
                response.__enter__.return_value.read.return_value=raw
                self.assertIsNone(inv.npm_latest("faceboard"))
        with patch.object(inv.urllib.request,"urlopen",side_effect=OSError):
            self.assertIsNone(inv.npm_latest("faceboard"))

    def test_mise_channel_and_apt_cached_candidates(self):
        with patch.object(inv,"command",return_value="24.25.0\n") as run:
            self.assertEqual(inv.mise_current("node"),"24.25.0")
            self.assertEqual(inv.mise_latest("node","24.24.0"),"24.25.0")
            self.assertEqual(run.call_args.args[0],["mise","latest","node@24"])
        with patch.object(inv,"command",return_value="3.14.12\n") as run:
            self.assertEqual(inv.mise_latest("python","3.14.11"),"3.14.12")
            self.assertEqual(run.call_args.args[0],["mise","latest","python@3.14"])
            self.assertIsNone(inv.mise_latest("python","abc"))
            self.assertIsNone(inv.mise_latest("node",None))
        with patch.object(inv,"command",return_value="labwc:\n  Installed: 0.9.3-1\n  Candidate: 0.9.4-1\n"):
            self.assertEqual(inv.apt_policy("labwc"),("0.9.3-1","0.9.4-1"))
        with patch.object(inv,"command",return_value="Listing...\nlabwc/now 1 [upgradable from: 0]\n"):
            self.assertEqual(inv.apt_count(),1)
        with patch.object(inv,"command",return_value=None):
            self.assertEqual(inv.apt_policy("labwc"),(None,None))
            self.assertIsNone(inv.apt_count())
            self.assertIsNone(inv.mise_current("node"))

    def test_mise_release_and_chromium_snap_vs_apt(self):
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"tag_name":"v2026.12.30"}'
        with patch.object(inv.urllib.request,"urlopen",return_value=response) as fetch:
            self.assertEqual(inv.mise_release(),"2026.12.30")
            self.assertEqual(fetch.call_args.args[0].full_url,"https://api.github.com/repos/jdx/mise/releases/latest")
        with patch.object(inv,"command",side_effect=["Name Version Rev\nchromium 158.0 1\n","Name Version Rev\nchromium 158.1 2\n"]):
            self.assertEqual(inv.chromium_row()["candidate"],"158.1")
        with patch.object(inv,"command",side_effect=["Name Version Rev\nchromium 158.0 1\n","All snaps up to date."]):
            self.assertEqual(inv.chromium_row()["candidate"],"158.0")
        with patch.object(inv,"command",return_value=None),patch.object(inv,"apt_policy",side_effect=[(None,"1.0"),(None,"2.0")]):
            self.assertIsNone(inv.chromium_row()["candidate"],"not an installed APT browser")
        with patch.object(inv,"command",return_value=None),patch.object(inv,"apt_policy",return_value=("1.0","1.1")):
            self.assertEqual(inv.chromium_row()["current"],"1.0")

    def test_inventory_separation_and_partial_results(self):
        with patch.dict(os.environ,{"FACEBOARD_APP_ROOT":"/fake"}), patch.object(inv,"installed_package",side_effect=lambda name,root:"1.0.0" if name=="faceboard" else None), patch.object(inv,"npm_latest",return_value="1.1.0") as npm, patch.object(inv,"mise_current",side_effect=["24.24.0",None]), patch.object(inv,"mise_latest",side_effect=lambda name,current:"24.25.0" if current else None),patch.object(inv,"apt_policy",return_value=("1.0","1.1")),patch.object(inv,"mise_release",return_value="2026.12.30"), patch.object(inv,"apt_count",return_value=2),patch.object(inv,"command",return_value=None),patch.object(inv.platform,"freedesktop_os_release",return_value={"VERSION_ID":"26.04"}):
            data=inv.collect()["updates"]
            self.assertEqual(data["user"][0],{"name":"faceboard","current":"1.0.0","candidate":"1.1.0","source":"npm"})
            self.assertEqual(data["aptCount"],2)
            self.assertTrue(all(r["source"] in ("npm","mise") for r in data["user"]))
            self.assertEqual(data["admin"][-2]["current"],"26.04")
            self.assertEqual(data["admin"][-1]["name"],"Muse SDK")
            npm.assert_called_once_with("faceboard")


    def test_voice_package_uses_separate_prefix_and_fixed_registry(self):
        with tempfile.TemporaryDirectory() as td, patch.object(inv.Path,'home',return_value=Path(td)):
            package=Path(td)/'.local/share/faceboard-voice/node_modules/faceboard-gemini'
            package.mkdir(parents=True)
            (package/'package.json').write_text('{"name":"faceboard-gemini","version":"0.1.3"}')
            self.assertEqual(inv.installed_package('faceboard-gemini',Path('/unrelated')),'0.1.3')
            self.assertNotIn('faceboard-gemini',inv.PACKAGES)
            response=MagicMock()
            response.__enter__.return_value.read.return_value=b'{"name":"faceboard-gemini","version":"0.1.4"}'
            with patch.object(inv.urllib.request,'urlopen',return_value=response) as fetch:
                self.assertEqual(inv.npm_latest('faceboard-gemini'),'0.1.4')
                self.assertEqual(fetch.call_args.args[0].full_url,'https://registry.npmjs.org/faceboard-gemini/latest')

if __name__=="__main__":
    unittest.main()

#!/usr/bin/env python3
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common/pending/settings"))
import update_apply as apply


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root / "app"
        self.app.mkdir()
        self.state = self.root / "state/update.json"
        for name in ("faceboard", "faceboard-setup"):
            package = self.app / "node_modules" / name
            package.mkdir(parents=True)
            (package / "package.json").write_text(json.dumps({"name":name,"version":"1.0.0" if name=="faceboard" else "0.1.4"}))
        (self.app / "package.json").write_text(json.dumps({"dependencies":{"faceboard":"1.0.0","faceboard-setup":"file:/old/setup.tgz"}}))
        for name, value in [("APP",self.app),("STATE",self.state),("LOCK",self.state.with_suffix(".lock")),("NODE_OVERRIDE",self.root/"units/zz-faceboard-node.conf"),("PYTHON_CONFIG",self.root/"config.toml"),("MISE",self.root/"mise")]:
            p=patch.object(apply,name,value)
            p.start()
            self.addCleanup(p.stop)

    def test_plan(self):
        for bad in [None,{},[],{"sudo":"1.0.0"},{"faceboard":"1.0.0; echo bad"},
                    {"faceboard":"01.0.1"},{"faceboard":"1.0.0-beta"}, {"faceboard":"1.0.0\n"}]:
            with self.assertRaises(ValueError):
                apply.validate_plan(bad)
        self.assertEqual(apply.validate_plan({"faceboard":"1.0.1"}), {"faceboard":"1.0.1"})
        self.assertTrue(apply.newer("1.0.9","1.0.10"))
        self.assertFalse(apply.newer("1.0.9","1.0.8"))
        self.assertFalse(apply.newer("1.0.9","2.0.0"))
        self.assertFalse(apply.newer("bad","1.0.10"))

    def test_inventory_and_unmanaged(self):
        rows=[{"name":"faceboard","current":"1.0.0","candidate":"1.0.1"},
              {"name":"faceboard-setup","current":"0.1.4","candidate":"0.1.4"},
              {"name":"Python","current":"3.14.1","candidate":"3.14.2"}]
        with patch.object(apply,"supported",return_value=True):
            self.assertEqual(apply.available(rows),["faceboard"])
            self.assertEqual(apply.installed(),{"faceboard":"1.0.0","faceboard-setup":"0.1.4"})
            (self.app/"package.json").write_text('{"dependencies":{"evil":"1"}}')
            self.assertEqual(apply.available(rows),[])

    def stage(self, stage, versions, node):
        self.assertEqual(node,"24.24.0")
        self.assertEqual(versions,{"faceboard":"1.0.1","faceboard-setup":"0.1.4"})
        (stage/"new-release").touch()

    def test_atomic_update_and_rollback(self):
        for success in (False, True):
            with patch.object(apply,"supported",return_value=True), patch.object(apply,"active",return_value=True), \
                 patch.object(apply,"idle_call",return_value=True), patch.object(apply,"running_node",return_value="24.24.0"), \
                 patch.object(apply.inventory,"npm_latest",return_value="1.0.1"), patch.object(apply,"stage_install",side_effect=self.stage), \
                 patch.object(apply,"healthy",side_effect=[success,True]), patch.object(apply,"command") as command:
                if success:
                    apply.update({"faceboard":"1.0.1"})
                    self.assertTrue((self.app/"new-release").exists())
                    self.assertEqual(len(list(self.root.glob("previous-*"))),1)
                    self.assertEqual(command.call_count,1)
                else:
                    with self.assertRaises(RuntimeError):
                        apply.update({"faceboard":"1.0.1"})
                    self.assertTrue((self.app/"package.json").exists())
                    self.assertFalse((self.app/"new-release").exists())
                    self.assertEqual(command.call_count,2)

    def test_invalid_and_call_started(self):
        with patch.object(apply,"supported",return_value=True),patch.object(apply,"active",return_value=True), \
             patch.object(apply,"idle_call",return_value=True),patch.object(apply,"running_node",return_value="24.24.0"),patch.object(apply.inventory,"npm_latest",return_value="1.0.2"), \
             patch.object(apply,"stage_install") as stage:
            with self.assertRaises(ValueError):
                apply.update({"faceboard":"1.0.1"})
            stage.assert_not_called()
        with patch.object(apply,"supported",return_value=True),patch.object(apply,"active",return_value=True), \
             patch.object(apply,"idle_call",return_value=False):
            with self.assertRaises(ValueError):
                apply.queue({"faceboard":"1.0.1"})

    def test_node_pin_and_rollback(self):
        start = "%h/.local/bin/mise exec node@24.24.0 -- %h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 --settings-command %h/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings --display-mode-file %h/.config/faceboard/kiosk-mode.json"
        with patch.object(apply,"command",return_value="[Service]\nExecStart=\nExecStart="+start),patch.object(apply,"running_node",return_value="24.24.0"):
            self.assertEqual(apply.node_command(),("24.24.0",start))
        with patch.object(apply,"command",return_value="ExecStart=/bin/sh"):
            with self.assertRaises(ValueError):
                apply.node_command()
        for good in (False, True):
            with patch.object(apply,"supported",return_value=True),patch.object(apply,"active",return_value=True), \
                 patch.object(apply,"idle_call",return_value=True),patch.object(apply,"running_node",side_effect=["24.24.0","24.25.0"]), \
                 patch.object(apply,"node_command",return_value=("24.24.0",start)),patch.object(apply.inventory,"mise_latest",return_value="24.25.0"), \
                 patch.object(apply,"install_node") as install,patch.object(apply,"command") as command,patch.object(apply,"healthy",side_effect=[good,True]):
                if good:
                    apply.update({"Node.js":"24.25.0"})
                    self.assertIn("node@24.25.0",apply.NODE_OVERRIDE.read_text())
                else:
                    with self.assertRaises(RuntimeError):
                        apply.update({"Node.js":"24.25.0"})
                    self.assertFalse(apply.NODE_OVERRIDE.exists())
                install.assert_called_once_with("24.25.0")
                self.assertEqual(command.call_count,2 if good else 4)

    def test_python_exact_pin_and_rollback(self):
        original='[tools]\nnode = "24.24.0"\npython = "3.14.11" # keep comment\n'
        apply.PYTHON_CONFIG.write_text(original)
        with patch.object(apply.inventory,"mise_current",return_value="3.14.11"):
            current,raw,span=apply.python_config()
            self.assertEqual(current,"3.14.11")
            self.assertEqual(apply.python_text(current,raw,span,"3.14.12"), original.replace("3.14.11","3.14.12"))
        self.assertFalse(apply.python_newer("3.14.11","3.15.0"))
        with patch.object(apply,"supported",return_value=True),patch.object(apply,"active",return_value=True), \
             patch.object(apply,"idle_call",return_value=True),patch.object(apply,"running_node",return_value="24.24.0"), \
             patch.object(apply.inventory,"mise_current",side_effect=["3.14.11","3.14.11","3.14.12"]), \
             patch.object(apply.inventory,"mise_latest",return_value="3.14.12"),patch.object(apply,"install_python"), \
             patch.object(apply,"command"),patch.object(apply,"healthy",side_effect=[False,True]):
            with self.assertRaises(RuntimeError):
                apply.update({"Python":"3.14.12"})
            self.assertEqual(apply.PYTHON_CONFIG.read_text(),original)

    def test_mise_update_uses_signed_self_update_and_rollback(self):
        apply.MISE.write_text("old")
        with patch.object(apply,"supported",return_value=True),patch.object(apply,"active",return_value=True), \
             patch.object(apply,"idle_call",return_value=True),patch.object(apply,"running_node",return_value="24.24.0"), \
             patch.object(apply.inventory,"mise_release",return_value="2027.1.1"), \
             patch.object(apply,"mise_version",side_effect=[(2026,12,21),(2027,1,1)]), \
             patch.object(apply,"healthy",side_effect=[False,True]),patch.object(apply,"command") as command:
            def run(args,**kwargs):
                if "self-update" in args:
                    self.assertEqual(args[1:],["self-update","--no-plugins","--yes","2027.1.1"])
                    args[0].write_text("new")
            command.side_effect=run
            with self.assertRaises(RuntimeError):
                apply.update({"mise":"2027.1.1"})
            self.assertEqual(apply.MISE.read_text(),"old")
        self.assertTrue(apply.mise_newer("2026.12.21","2027.1.1"))

    def test_worker_state(self):
        self.assertEqual(apply.status(),"idle")
        with patch.object(apply,"update",side_effect=ValueError("unsafe")):
            apply.worker({"faceboard":"1.0.1"})
        self.assertEqual(apply.status(),"failed")
        with patch.object(apply,"update"):
            apply.worker({"faceboard":"1.0.1"})
        self.assertEqual(apply.status(),"complete")



    def voice_fixture(self):
        voice = self.root / 'voice'
        voice.mkdir()
        package = voice / 'node_modules/faceboard-gemini'
        package.mkdir(parents=True)
        (package/'package.json').write_text('{"name":"faceboard-gemini","version":"0.1.3"}')
        (voice/'package.json').write_text('{"dependencies":{"faceboard-gemini":"0.1.3"}}')
        for name, value in [('VOICE',voice),('VOICE_KEY',self.root/'config/gemini-key.json')]:
            p=patch.object(apply,name,value);p.start();self.addCleanup(p.stop)
        return voice

    def test_voice_candidate_is_separate_and_guarded(self):
        voice=self.voice_fixture()
        rows=[{'name':'faceboard-gemini','current':'0.1.3','candidate':'0.1.4'}]
        with patch.object(apply,'supported',return_value=True),patch.object(apply,'idle_call',return_value=True),patch.object(apply,'voice_ready',return_value=False):
            self.assertEqual(apply.available(rows),[])
        with patch.object(apply,'supported',return_value=True),patch.object(apply,'idle_call',return_value=True),patch.object(apply,'voice_ready',return_value=True):
            self.assertIn('faceboard-gemini',apply.available(rows))
        self.assertNotIn('faceboard-gemini',apply.installed())
        self.assertEqual(apply.voice_installed(),'0.1.3')
        self.assertEqual(apply.validate_plan({'faceboard-gemini':'0.1.4'}),{'faceboard-gemini':'0.1.4'})
        (voice/'package.json').write_text('{"dependencies":{"faceboard-gemini":"0.1.3","evil":"1.0.0"}}')
        with self.assertRaises(ValueError):apply.voice_installed()

    def test_voice_ready_needs_exact_reviewed_service_and_muse(self):
        self.voice_fixture()
        expected='%h/.local/bin/mise exec -- node %h/.local/share/faceboard-voice/node_modules/faceboard-gemini/bin/faceboard-gemini.js'
        states={('faceboard-gemini.service','LoadState'):'loaded',('faceboard-gemini.service','ActiveState'):'inactive',('faceboard-gemini.service','UnitFileState'):'disabled',('faceboard-muse.service','ActiveState'):'active'}
        def command(args,**kwargs):
            if 'cat' in args:return '[Service]\nExecStart='+expected
            return states[(args[3],args[5])]
        with patch.object(apply,'command',side_effect=command):
            self.assertTrue(apply.voice_ready())
            states[('faceboard-gemini.service','ActiveState')]='active'
            self.assertFalse(apply.voice_ready())
        with patch.object(apply,'command',return_value='ExecStart=/bin/sh'):
            self.assertFalse(apply.voice_ready())

    def stage_voice_fixture(self,stage,version,node,mise):
        self.assertEqual(version,'0.1.4')
        self.assertEqual(node,'24.24.0')
        package=stage/'node_modules/faceboard-gemini'
        package.mkdir(parents=True)
        (package/'package.json').write_text(json.dumps({'name':'faceboard-gemini','version':version}))
        (stage/'package.json').write_text(json.dumps({'dependencies':{'faceboard-gemini':version}}))

    def test_voice_only_update_and_rollback_never_restart_services(self):
        voice=self.voice_fixture()
        for success in (False,True):
            with patch.object(apply,'supported',return_value=True),patch.object(apply,'active',return_value=True),patch.object(apply,'idle_call',return_value=True),patch.object(apply,'voice_ready',return_value=True),patch.object(apply,'running_node',return_value='24.24.0'),patch.object(apply.inventory,'npm_latest',return_value='0.1.4'),patch.object(apply,'stage_voice',side_effect=self.stage_voice_fixture),patch.object(apply,'healthy',side_effect=[success,True]),patch.object(apply,'command') as command:
                if success:
                    apply.update({'faceboard-gemini':'0.1.4'})
                    self.assertEqual(apply.voice_installed(),'0.1.4')
                    self.assertEqual(len(list(self.root.glob('previous-voice-*'))),1)
                else:
                    with self.assertRaises(RuntimeError):apply.update({'faceboard-gemini':'0.1.4'})
                    self.assertEqual(apply.voice_installed(),'0.1.3')
                    self.assertEqual(len(list(self.root.glob('previous-voice-*'))),0)
                command.assert_not_called()
                self.assertEqual(apply.installed()['faceboard'],'1.0.0')

    def test_voice_update_rejects_active_provider_and_combined_rollback(self):
        self.voice_fixture()
        with patch.object(apply,'supported',return_value=True),patch.object(apply,'active',return_value=True),patch.object(apply,'idle_call',return_value=True),patch.object(apply,'voice_ready',return_value=False):
            with self.assertRaises(ValueError):apply.queue({'faceboard-gemini':'0.1.4'})
            with self.assertRaises(ValueError):apply.update({'faceboard-gemini':'0.1.4'})
        def latest(name):return '0.1.4' if name=='faceboard-gemini' else '1.0.1'
        with patch.object(apply,'supported',return_value=True),patch.object(apply,'active',return_value=True),patch.object(apply,'idle_call',return_value=True),patch.object(apply,'voice_ready',return_value=True),patch.object(apply,'running_node',return_value='24.24.0'),patch.object(apply.inventory,'npm_latest',side_effect=latest),patch.object(apply,'stage_voice',side_effect=self.stage_voice_fixture),patch.object(apply,'stage_install',side_effect=self.stage),patch.object(apply,'healthy',side_effect=[False,True]),patch.object(apply,'command') as command:
            with self.assertRaises(RuntimeError):apply.update({'faceboard':'1.0.1','faceboard-gemini':'0.1.4'})
            self.assertEqual(apply.voice_installed(),'0.1.3')
            self.assertEqual(apply.installed()['faceboard'],'1.0.0')
            self.assertEqual(command.call_count,2)


    def test_voice_stage_registry_install_and_syntax_check(self):
        stage=self.root/'stage';stage.mkdir()
        package=stage/'node_modules/faceboard-gemini';(package/'bin').mkdir(parents=True)
        (package/'package.json').write_text('{"name":"faceboard-gemini","version":"0.1.4"}')
        executable=package/'bin/faceboard-gemini.js';executable.write_text('');executable.chmod(0o755)
        with patch.object(apply,'command') as command:
            apply.stage_voice(stage,'0.1.4','24.24.0')
            first=command.call_args_list[0].args[0]
            self.assertIn('faceboard-gemini@0.1.4',first)
            self.assertIn('--ignore-scripts',first)
            self.assertIn('--save-exact',first)
            self.assertIn('--registry=https://registry.npmjs.org',first)
            self.assertIn(stage,first)
            self.assertEqual(command.call_args_list[1].args[0][-3:],['node','--check',executable])
            with self.assertRaises(ValueError):apply.stage_voice(stage,'0.1.5','24.24.0')

if __name__ == "__main__":
    unittest.main()

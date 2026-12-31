import hashlib, importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"common/dev-shell"))
from shell_trial import approve, local_base, apply, strict_command
from runner import git_env
spec=importlib.util.spec_from_file_location("adapter",ROOT/"common/dev-shell/shell-trial-adapter.py")
adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
def fixture(root):
    home=root/"home";home.mkdir();source=root/"source";source.mkdir(mode=0o700)
    work=root/"work";work.mkdir()
    def git(path,*args):
        return subprocess.check_output(["/usr/bin/git","-c","core.hooksPath=/dev/null",*args],cwd=path,env=git_env(home),stderr=subprocess.DEVNULL).strip().decode()
    git(source,"init","--bare","--template=")
    git(work,"init","--template=")
    (work/"README.md").write_text("# Example\n")
    (work/"hello.py").write_text("print('base')\n")
    (work/"hello.mjs").write_text("export const value = 1;\n")
    (work/"secret.txt").write_text("SYNTHETIC_PRIVATE_SENTINEL\n")
    git(work,"add",".");git(work,"commit","-m","fixture")
    sha=git(work,"rev-parse","HEAD")
    git(work,"push",str(source),"HEAD:refs/heads/main")
    c={"version":1,"files":{"README.md":"# Improved\n","hello.py":"print('candidate')\n","hello.mjs":"export const value = 2;\n"}}
    a={"version":1,"repo":"freddiefujiwara/fixture","baseSha":sha,"allowPublicSource":True,"maxFileBytes":16384,"files":sorted(c["files"]),"changes":{p:hashlib.sha256(v.encode()).hexdigest() for p,v in c["files"].items()},"checks":[{"id":"readme-text","path":"README.md"},{"id":"python-syntax","path":"hello.py"},{"id":"node-module-syntax","path":"hello.mjs"}]}
    for name,value in (("approval.json",a),("candidate.json",c)):
        file=root/name;file.write_text(json.dumps(value));file.chmod(0o600)
    return home,source,a,c
class ShellTrial(unittest.TestCase):
    def test_approval_and_git(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);home,source,a,c=fixture(root)
            a,values=approve(a,c);base=local_base(source,a,home)
            self.assertEqual(set(base),set(values))
            self.assertNotIn(b"SYNTHETIC_PRIVATE_SENTINEL",b"".join(base.values()))
            with self.assertRaises(ValueError):approve(a,{**c,"files":{"README.md":"wrong"}})
            with self.assertRaises(ValueError):local_base(source,{**a,"files":["nope"]},home)
            link=root/"linked-source";link.symlink_to(source,target_is_directory=True)
            with self.assertRaises(ValueError):local_base(link,a,home)
            (source/"objects").chmod(0o777)
            with self.assertRaises(ValueError):local_base(source,a,home)
            (source/"objects").chmod(0o755)
            (source/"config").write_text("[include]\npath=/etc/gitconfig\n")
            with self.assertRaises(ValueError):local_base(source,a,home)
    def test_exact_tree_and_syntax(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);files={"sub/a.py":b"x=1\n","README.md":b"# Test\n"}
            (root/"sub").mkdir()
            for p,v in files.items():(root/p).write_bytes(v)
            adapter.verify_tree(root,files)
            adapter.run_checks(root,files,[{"id":"python-syntax","path":"sub/a.py"}])
            with self.assertRaises(SyntaxError):adapter.run_checks(root,{"sub/a.py":b"x=\n"},[{"id":"python-syntax","path":"sub/a.py"}])
            (root/"extra").symlink_to("README.md")
            with self.assertRaises(ValueError):adapter.verify_tree(root,files)
            (root/"extra").unlink()
            os.link(root/"README.md",root/"unexpected")
            with self.assertRaises(ValueError):adapter.verify_tree(root,files)
    def test_dry_run_entrypoint(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);_,source,a,c=fixture(root)
            p=subprocess.run(["/usr/bin/python3","-I","-B",str(ROOT/"common/dev-shell/shell_trial.py"),"--approval",str(root/"approval.json"),"--candidate",str(root/"candidate.json"),"--source",str(root/"missing")],capture_output=True)
            self.assertEqual(p.returncode,0);self.assertEqual(json.loads(p.stdout),{"ok":True,"status":"dry_run"})
if __name__=="__main__":
    if "--actual" in sys.argv:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);_,source,a,c=fixture(root)
            cli=["node",str(ROOT/"bin/faceboard-setup.mjs"),"dev-shell","trial","--approval",str(root/"approval.json"),"--source",str(source),"--candidate",str(root/"candidate.json"),"--apply"]
            p=subprocess.run(cli,capture_output=True)
            assert p.stdout, {"returncode":p.returncode,"stdoutPresent":bool(p.stdout),"stderrPresent":bool(p.stderr)}
            result=json.loads(p.stdout)
            assert p.returncode==0 and result["status"]=="verified" and result["changedPaths"]==a["files"],result
            # Source is unchanged; exact actual check fails for validly approved invalid syntax.
            c["files"]["hello.py"]="x=\n";a["changes"]["hello.py"]=hashlib.sha256(b"x=\n").hexdigest()
            (root/"candidate.json").write_text(json.dumps(c));(root/"approval.json").write_text(json.dumps(a))
            p=subprocess.run(cli,capture_output=True)
            assert p.returncode==1 and json.loads(p.stdout)=={"ok":False,"code":"sandbox_checks_failed"}
        print("actual npm CLI strict sandbox + Git success and syntax rejection")
    else:unittest.main()

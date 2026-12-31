#!/usr/bin/python3 -I
"""Disposable CI-only stock Ubuntu policy trial. Never use on a real device."""
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[2]/"common"
sys.path.insert(0,str(ROOT/"dev-shell"))
sys.path.insert(0,str(ROOT/"dev-runner"))
from policy_audit import PROFILE_PATHS, BWRAP, metadata, capabilities, loaded_profiles, audit
from runner import sandbox_command,adapter_copy
from probe import host_namespaces,execute

STOCK=PROFILE_PATHS["packaged"]
PARSER="/usr/sbin/apparmor_parser"
SUDO="/usr/bin/sudo"
EXPECTED=("bwrap","unpriv_bwrap")


def fixed_call(args,*,timeout=15):
    # Private output only; callers use fixed classifications and never print it.
    return subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},timeout=timeout)


def loaded():
    def read(path,limit):
        result=fixed_call([SUDO,"-n","/bin/cat",str(path)])
        if result.returncode or len(result.stdout)>limit:
            raise ValueError("unreadable profiles")
        return result.stdout
    return loaded_profiles(read)


def stock_verified():
    profile=metadata(STOCK,131072)
    binary=metadata(BWRAP,32*1024*1024)
    if (profile["state"]!="present" or profile["setuid"] or binary["state"]!="present" or
            binary["setuid"] or capabilities(BWRAP)!="absent"):
        return False
    owners=fixed_call(["/usr/bin/dpkg-query","-S",str(STOCK)])
    if owners.returncode or not re.fullmatch(rb"apparmor-profiles(?::[a-z0-9-]+)?: "+re.escape(str(STOCK).encode())+rb"\n",owners.stdout):
        return False
    owner=fixed_call(["/usr/bin/dpkg-query","-S",str(BWRAP)])
    if owner.returncode or not re.fullmatch(rb"bubblewrap(?::[a-z0-9-]+)?: "+re.escape(str(BWRAP).encode())+rb"\n",owner.stdout):
        return False
    # apt-installed trusted package checksums; no raw output.
    for package in ("apparmor-profiles","bubblewrap"):
        check=fixed_call(["/usr/bin/dpkg","-V",package],timeout=30)
        if check.returncode or check.stdout:
            return False
    return True


def restriction_read():
    path=Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    try:
        with path.open("rb") as f: raw=f.read(16)
    except OSError:
        try:
            response=fixed_call([SUDO,"-n","/bin/cat",str(path)])
            if response.returncode or len(response.stdout)>16:return "unknown",None
            raw=response.stdout
        except Exception:
            return "unknown",None
    if raw.strip() not in (b"0",b"1"):return "unknown",None
    import hashlib
    return ("enabled" if raw.strip()==b"1" else "disabled"),hashlib.sha256(raw).hexdigest()


def trial_inner():
    # This test can load stock profiles, expressly limited to disposable
    # GitHub-hosted Ubuntu 24.04 job. Never use on any real/user device.
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("CI")!="true" or os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted" or os.environ.get("FACEBOARD_DISPOSABLE_POLICY_CI")!="1":
        return {"ok":False,"code":"disposable_ci_required"}
    if os.getuid()==0:
        return {"ok":False,"code":"unprivileged_required"}
    try:
        os_release=Path("/etc/os-release").read_text()
        if not re.search(r'(?m)^ID="?ubuntu"?$',os_release) or not re.search(r'(?m)^VERSION_ID="?24\.04"?$',os_release):
            return {"ok":False,"code":"wrong_ci_os"}
    except OSError:
        return {"ok":False,"code":"wrong_ci_os"}
    state=audit()
    restriction,before_hash=restriction_read()
    result={"ok":False,"code":"policy_unavailable","hostRestriction":restriction,"hostRestrictionHash":before_hash,"profileAction":"none"}
    added=False
    try:
        if restriction not in {"enabled","disabled"}:
            return {**result,"code":"restriction_unknown"}
        if state["kernel"]["apparmor"]!="enabled":
            return {**result,"code":"apparmor_unavailable"}
        if not stock_verified():
            return {**result,"code":"stock_unverified"}
        # Existing local overrides may change the stock policy; never modify.
        if any(os.path.lexists(PROFILE_PATHS[name]) for name in ("localBwrap","localPayload")):
            return {**result,"code":"local_override_present"}
        before=loaded()
        if any(value=="unknown" for value in before.values()):
            return {**result,"code":"loaded_state_unknown"}
        installed=state["profiles"]["installed"]
        # Never replace existing profiles, even if the installed bytes appear identical.
        if before=={"bwrap":"absent","unpriv_bwrap":"absent"} and installed["state"]=="missing":
            # Compile exactly two known profile names; never load a package
            # file that contains an extra profile definition.
            names=fixed_call([PARSER,"--skip-cache","--names",str(STOCK)])
            if names.returncode or sorted(names.stdout.decode("ascii").splitlines())!=sorted(EXPECTED):
                return {**result,"code":"stock_profile_names_unverified"}
            # Compile exact package bytes without touching kernel or caches first.
            compiled=fixed_call([SUDO,"-n",PARSER,"--skip-cache","--skip-kernel-load","-a",str(STOCK)])
            if compiled.returncode:
                return {**result,"code":"stock_compile_failed"}
            # Recheck to avoid replacing any previously/externally loaded profile.
            if loaded()!=before or os.path.lexists(PROFILE_PATHS["installed"]):
                return {**result,"code":"profile_conflict"}
            load=fixed_call([SUDO,"-n",PARSER,"--skip-cache","-a",str(STOCK)])
            if load.returncode:
                return {**result,"code":"stock_load_failed"}
            added=True
            result["profileAction"]="stock_added"
        elif before=={"bwrap":"enforce","unpriv_bwrap":"enforce"} and state["profileMatch"]=="identical":
            result["profileAction"]="existing_identical"
        else:
            return {**result,"code":"profile_conflict"}
        if loaded()!={"bwrap":"enforce","unpriv_bwrap":"enforce"}:
            return {**result,"code":"stock_not_enforced"}
        with tempfile.TemporaryDirectory(prefix="faceboard-policy-ci-") as folder:
            root=Path(folder);work=root/"work";work.mkdir(mode=0o700)
            marker=secrets.token_hex(16);(work/"probe-marker").write_text(marker)
            adapter=root/"adapter"
            adapter_copy(Path(__file__).with_name("policy-probe-adapter.py"),adapter)
            command=sandbox_command(work,adapter)
            index=command.index("--unshare-all")+1
            command[index:index]=["--unshare-user","--disable-userns","--assert-userns-disabled"]
            code=execute(command,{"version":1,"namespaces":host_namespaces(),"marker":marker})
        result.update(ok=code=="available",code=code)
    except Exception:
        result.update(ok=False,code="policy_unavailable")
    finally:
        if added:
            # Own newly added profiles only. Do not unload any preexisting or
            # conflicting profile. This is a disposable runner, not a device.
            try:
                if loaded()=={"bwrap":"enforce","unpriv_bwrap":"enforce"}:
                    remove=fixed_call([SUDO,"-n",PARSER,"--skip-cache","-R",str(STOCK)])
                    if remove.returncode or loaded()!={"bwrap":"absent","unpriv_bwrap":"absent"}:
                        result.update(ok=False,code="stock_cleanup_failed")
                else:
                    result.update(ok=False,code="stock_cleanup_conflict")
            except Exception:
                result.update(ok=False,code="stock_cleanup_failed")
    return result


def trial():
    result=trial_inner()
    if "hostRestriction" in result:
        after,after_hash=restriction_read()
        result["hostRestrictionAfter"]=after
        result["hostRestrictionHashAfter"]=after_hash
        result["restrictionUnchanged"]=(after==result["hostRestriction"] and after in {"enabled","disabled"} and after_hash==result["hostRestrictionHash"])
        if not result["restrictionUnchanged"]:
            result.update(ok=False,code="restriction_not_verified_unchanged")
    return result


def main():
    if len(sys.argv)!=1:return 2
    import signal
    def stop(*_):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    result=trial()
    print(json.dumps(result,separators=(",",":")))
    return 0 if result["ok"] else 1


if __name__=="__main__":sys.exit(main())

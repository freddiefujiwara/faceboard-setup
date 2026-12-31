#!/usr/bin/env node
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {join} from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const profiles = ['surface-go2', 'thinkpad'];
const args = process.argv.slice(2);
const help = `Usage: faceboard-setup bootstrap [--dry-run|--apply]
       faceboard-setup voice [--dry-run|--apply]
       faceboard-setup capabilities [--dry-run|--apply]
       faceboard-setup dev-jobs [--dry-run|--apply]
       faceboard-setup dev-pipeline [--dry-run|--apply]
       faceboard-setup dev-local [--dry-run|--apply]
       faceboard-setup dev-local-v2 [--dry-run|--apply]
       faceboard-setup dev-local-v3 [--dry-run|--apply]
       faceboard-setup dev-shell probe|policy-audit
       faceboard-setup dev-shell trial --approval FILE --source BARE_REPO --candidate FILE [--apply]
       faceboard-setup desktop [--dry-run|--apply]
       faceboard-setup surface-go2 [--dry-run|--apply]
       faceboard-setup --list
       faceboard-setup --docs PROFILE
       faceboard-setup --path

Default: dry-run. The profiles are not complete device installers.
ThinkPad is not ready. Pending templates are not enabled automatically.`;
function main() {
  if (!args.length || args.length === 1 && ['--help','-h'].includes(args[0])) {
    console.log(help); return 0;
  }
  if (args.length === 1 && args[0] === '--list') {
    console.log('surface-go2: reviewed partial profile\nthinkpad: not ready'); return 0;
  }
  if (args.length === 1 && args[0] === '--path') {
    console.log(root); return 0;
  }
  if (args.length === 2 && args[0] === '--docs' && profiles.includes(args[1])) {
    console.log(readFileSync(join(root,'devices',args[1],'README.md'),'utf8')); return 0;
  }
  if (args[0] === 'dev-shell' && args[1] === 'trial') {
    // Trusted local operator only: exact options, no shell, inherited secrets,
    // model-call or remote job endpoint. Python repeats every validation.
    const path = value => typeof value === 'string' && value.startsWith('/') &&
      value.length <= 4096 && !/[\u0000-\u001f\u007f]/.test(value);
    if (process.platform !== 'linux' || ![8,9].includes(args.length) ||
        args[2] !== '--approval' || !path(args[3]) ||
        args[4] !== '--source' || !path(args[5]) ||
        args[6] !== '--candidate' || !path(args[7]) ||
        (args.length === 9 && args[8] !== '--apply')) {
      console.error('Usage: faceboard-setup dev-shell trial --approval FILE --source BARE_REPO --candidate FILE [--apply]');
      return 2;
    }
    const result=spawnSync('/usr/bin/python3',['-I','-B',join(root,'common','dev-shell','shell_trial.py'),...args.slice(2)],{
      cwd:'/',env:{PATH:'/usr/bin:/bin',LANG:'C.UTF-8',LC_ALL:'C.UTF-8'},stdio:['ignore','pipe','ignore'],
      encoding:'utf8',timeout:360000,maxBuffer:32768,killSignal:'SIGKILL'
    });
    const fail=()=>{console.log('{"ok":false,"code":"trial_unavailable"}');return 1;};
    if(result.error)return fail();
    const exact=(v,keys)=>v!==null&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===keys;
    const statuses=['approval_invalid','candidate_invalid','source_invalid','unprivileged_required','isolation_unavailable','runtime_unavailable','sandbox_checks_failed'];
    const pathOk=v=>typeof v==='string'&&/^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}(\/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}){0,3}$/.test(v);
    const checks={'readme-text':'.md','python-syntax':'.py','node-syntax':'.js','node-module-syntax':'.mjs'};
    try {
      const value=JSON.parse(result.stdout);
      if(result.status===1&&exact(value,'code,ok')&&value.ok===false&&statuses.includes(value.code)){
        console.log(JSON.stringify(value));return 1;
      }
      if(result.status!==0||value?.ok!==true)return fail();
      if(args.length===8){
        if(!exact(value,'ok,status')||value.status!=='dry_run')return fail();
      }else{
        if(!exact(value,'baseSha,changedPaths,checks,ok,proposalDigest,status')||value.status!=='verified'||
          typeof value.baseSha!=='string'||!/^[0-9a-f]{40}$/.test(value.baseSha)||
          typeof value.proposalDigest!=='string'||!/^[0-9a-f]{64}$/.test(value.proposalDigest)||
          !Array.isArray(value.changedPaths)||!value.changedPaths.length||value.changedPaths.length>8||
          !value.changedPaths.every(pathOk)||[...new Set(value.changedPaths)].sort().join()!==value.changedPaths.join()||
          !Array.isArray(value.checks)||!value.checks.length||value.checks.length>8||
          !value.checks.every(v=>exact(v,'id,path')&&Object.hasOwn(checks,v.id)&&pathOk(v.path)&&v.path.endsWith(checks[v.id]))||
          !value.changedPaths.every(p=>value.checks.some(c=>c.path===p)))return fail();
      }
      console.log(JSON.stringify(value));return 0;
    }catch{return fail();}
  }
  if (args[0] === 'dev-shell') {
    if (args.length !== 2 || !['probe','policy-audit'].includes(args[1]) || process.platform !== 'linux') {
      console.error('Usage: faceboard-setup dev-shell probe|policy-audit (Linux only)');
      return 2;
    }
    if (args[1] === 'policy-audit') {
      const result = spawnSync('/usr/bin/python3',['-I','-B',join(root,'common','dev-shell','policy_audit.py')],{
        cwd:'/',env:{PATH:'/usr/bin:/bin',LANG:'C',LC_ALL:'C'},
        stdio:['ignore','pipe','ignore'],encoding:'utf8',timeout:20000,maxBuffer:8192,killSignal:'SIGKILL'
      });
      const fail=()=>{console.log('{"ok":false,"code":"audit_unavailable"}');return 1;};
      const keys=(value,names)=>value!==null&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===names.split(',').sort().join(',');
      const statuses=['present','missing','unsafe','unknown'];
      const metadata=(value,binary=false)=>keys(value,'state,rootOwned,safeMode,setuid,sha256'+(binary?',fileCapabilities':''))&&statuses.includes(value.state)&&
        ['rootOwned','safeMode','setuid'].every(k=>value[k]===null||typeof value[k]==='boolean')&&
        (value.sha256===null||typeof value.sha256==='string'&&/^[a-f0-9]{64}$/.test(value.sha256))&&
        (!binary||['present','absent','unknown'].includes(value.fileCapabilities));
      const toggles=['enabled','disabled','unknown'];
      const modes=['enforce','complain','kill','unconfined','prompt','absent','unknown'];
      const packageMeta=value=>keys(value,'state,version')&&['installed','missing','unknown'].includes(value.state)&&
        (value.version===null||typeof value.version==='string'&&/^[0-9][A-Za-z0-9.+:~_\-]{0,127}$/.test(value.version));
      try{
        if(result.error||result.status!==0)return fail();
        const a=JSON.parse(result.stdout);
        if(!keys(a,'version,bwrap,kernel,packages,profiles,profileMatch,loaded')||a.version!==1||!metadata(a.bwrap,true)||
          !keys(a.kernel,'apparmor,restrictUnprivilegedUserns')||!Object.values(a.kernel).every(v=>toggles.includes(v))||
          !keys(a.packages,'bubblewrap,apparmor,apparmor-profiles')||!Object.values(a.packages).every(packageMeta)||
          !keys(a.profiles,'packaged,installed,localBwrap,localPayload')||!Object.values(a.profiles).every(v=>metadata(v))||
          !['identical','different','unknown'].includes(a.profileMatch)||!keys(a.loaded,'bwrap,unpriv_bwrap')||
          !Object.values(a.loaded).every(v=>modes.includes(v)))return fail();
        console.log(JSON.stringify(a));return 0;
      }catch{return fail();}
    }
    const fallback = code => {
      console.log(JSON.stringify({version:1,ready:false,code,apparmor:'unknown',dependencies:{bwrap:false,git:false,prlimit:false,python3:false}}));
      return 1;
    };
    // Only a fixed, unprivileged diagnostic; no user arguments, inherited
    // credentials, stderr, or arbitrary output are returned.
    const result = spawnSync('/usr/bin/python3', ['-I','-B',join(root,'common','dev-shell','probe.py')], {
      cwd:'/', env:{PATH:'/usr/bin:/bin',LANG:'C',LC_ALL:'C'},
      stdio:['ignore','pipe','ignore'], encoding:'utf8', timeout:60000,
      maxBuffer:8192, killSignal:'SIGKILL'
    });
    if (result.error) return fallback(result.error.code === 'ETIMEDOUT' ? 'timeout' : 'isolation_failed');
    const codes = ['available','missing_dependencies','namespace_denied','loopback_denied','timeout','isolation_failed','unprivileged_required','isolation_input_failed','isolation_namespace_failed','isolation_environment_failed','isolation_private_paths_failed','isolation_mount_failed','isolation_worktree_failed','isolation_network_failed'];
    try {
      const value = JSON.parse(result.stdout);
      if (value === null || typeof value !== 'object' || Array.isArray(value) ||
          Object.keys(value).sort().join(',') !== 'apparmor,code,dependencies,ready,version' ||
          value.version !== 1 || typeof value.ready !== 'boolean' ||
          !codes.includes(value.code) || !['restricted','unrestricted','unknown'].includes(value.apparmor) ||
          value.dependencies === null || typeof value.dependencies !== 'object' || Array.isArray(value.dependencies) ||
          Object.keys(value.dependencies).sort().join(',') !== 'bwrap,git,prlimit,python3' ||
          Object.values(value.dependencies).some(item => typeof item !== 'boolean') ||
          (value.ready && !Object.values(value.dependencies).every(Boolean)) ||
          value.ready !== (value.code === 'available') || result.status !== (value.ready ? 0 : 1)) {
        return fallback('isolation_failed');
      }
      console.log(JSON.stringify({version:1,ready:value.ready,code:value.code,apparmor:value.apparmor,dependencies:{bwrap:value.dependencies.bwrap,git:value.dependencies.git,prlimit:value.dependencies.prlimit,python3:value.dependencies.python3}}));
      return result.status;
    } catch { return fallback('isolation_failed'); }
  }
  if (['bootstrap','desktop','voice','capabilities','dev-jobs','dev-pipeline','dev-local','dev-local-v2','dev-local-v3'].includes(args[0]) && args.length <= 2 && (!args[1] || ['--dry-run','--apply'].includes(args[1]))) {
    if (process.platform !== 'linux') { console.error('Linux is required for device setup.'); return 2; }
    const result = spawnSync('bash', [join(root,'common',args[0] === 'bootstrap' ? 'bootstrap.sh' : args[0]+'/install.sh'),args[1] || '--dry-run'], {stdio:'inherit'});
    if (result.error) { console.error('Could not start bash.'); return 1; }
    return result.status ?? 1;
  }
  if (!profiles.includes(args[0]) || args.length > 2 ||
      (args[1] && !['--dry-run','--apply'].includes(args[1]))) {
    console.error(help); return 2;
  }
  if (process.platform !== 'linux') {
    console.error('Linux is required for device setup.'); return 2;
  }
  const result = spawnSync('bash', [join(root,'setup.sh'),args[0],args[1] || '--dry-run'], {stdio:'inherit'});
  if (result.error) { console.error('Could not start bash.'); return 1; }
  return result.status ?? 1;
}
process.exitCode = main();

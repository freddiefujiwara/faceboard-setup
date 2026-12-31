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
       faceboard-setup dev-shell probe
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
  if (args[0] === 'dev-shell') {
    if (args.length !== 2 || args[1] !== 'probe' || process.platform !== 'linux') {
      console.error('Usage: faceboard-setup dev-shell probe (Linux only)');
      return 2;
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
  if (['bootstrap','desktop','voice','capabilities','dev-jobs','dev-pipeline','dev-local'].includes(args[0]) && args.length <= 2 && (!args[1] || ['--dry-run','--apply'].includes(args[1]))) {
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

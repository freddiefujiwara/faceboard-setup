import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync, readdirSync, rmSync, readFileSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const cli = new URL('../bin/faceboard-setup.mjs',import.meta.url);
const run = (home,...args) => spawnSync(process.execPath,[cli.pathname,...args],
  {encoding:'utf8',env:{...process.env,HOME:home}});
test('list, docs, help and path are read-only; unsafe inputs rejected',()=>{
 const home=mkdtempSync(join(tmpdir(),'faceboard-cli-test-'));
 try {
  assert.match(run(home,'--help').stdout,/Default: dry-run/);
  assert.match(run(home,'bootstrap').stdout,/Faceboard 1.0.14/);
  assert.match(run(home,'desktop').stdout,/Labwc, Waybar/);
  assert.match(run(home,'voice').stdout,/Keep Muse active/);
  assert.match(run(home,'capabilities').stdout,/Keep existing browser and voice services unchanged/);
  assert.equal(run(home,'capabilities','--apply','extra').status,2);
  assert.equal(run(home,'voice','--apply','extra').status,2);
  assert.equal(run(home,'desktop','--apply','extra').status,2);
  assert.equal(run(home,'bootstrap','--apply','extra').status,2);
  assert.match(run(home,'--list').stdout,/thinkpad: not ready/);
  assert.match(run(home,'--docs','surface-go2').stdout,/Surface Go 2/);
  assert.match(run(home,'--docs','thinkpad').stdout,/ThinkPad/);
  assert.equal(run(home,'--docs','../secret').status,2);
  assert.equal(run(home,'surface-go2','--apply','extra').status,2);
  assert.equal(run(home,'invalid').status,2);
  assert.equal(run(home,'thinkpad','--apply').status,2);
  assert.equal(run(home,'--path').stdout.trim(),fileURLToPath(new URL('../',import.meta.url)));
  assert.deepEqual(readdirSync(home),[]);
 } finally {rmSync(home,{recursive:true,force:true});}
});
test('dry run is default; reviewed apply excludes pending features',()=>{
 const home=mkdtempSync(join(tmpdir(),'faceboard-cli-test-'));
 try {
  assert.match(run(home,'surface-go2').stdout,/--dry-run/);
  assert.deepEqual(readdirSync(home),[]);
  const result=run(home,'surface-go2','--apply');
  if(process.getuid()===0) {assert.equal(result.status,2);return;}
  assert.equal(result.status,0,result.stderr);
  assert.match(readFileSync(join(home,'.config/systemd/user/faceboard.service'),'utf8'),/Description=Faceboard display/);
  assert.deepEqual(readdirSync(join(home,'.config')).sort(),['pipewire','systemd']);
 } finally {rmSync(home,{recursive:true,force:true});}
});
test('optional development fixture install copies fixed executables, no service',()=>{
 const home=mkdtempSync(join(tmpdir(),'faceboard-dev-install-'));
 try{
  assert.match(run(home,'dev-jobs').stdout,/No service is started/);
  assert.deepEqual(readdirSync(home),[]);
  const first=run(home,'dev-jobs','--apply');
  if(process.getuid()===0){assert.equal(first.status,2);return;}
  assert.equal(first.status,0,first.stderr);
  assert.deepEqual(readdirSync(join(home,'.local/bin')).sort(),['faceboard-dev-job','faceboard-dev-job-worker']);
  assert.equal(run(home,'dev-jobs','--apply').status,0);
  assert.deepEqual(readdirSync(home),['.local']);
 }finally{rmSync(home,{recursive:true,force:true});}
});
test('optional pipeline install is separate and refuses changed modules',()=>{
 const home=mkdtempSync(join(tmpdir(),'faceboard-pipeline-install-'));
 try{
  assert.match(run(home,'dev-pipeline').stdout,/No service is started/);
  assert.deepEqual(readdirSync(home),[]);
  const first=run(home,'dev-pipeline','--apply');
  if(process.getuid()===0){assert.equal(first.status,2);return;}
  assert.equal(first.status,0,first.stderr);
  assert.deepEqual(readdirSync(join(home,'.local/bin')).sort(),['faceboard-dev-job','faceboard-dev-pipeline-worker']);
  assert.equal(run(home,'dev-pipeline','--apply').status,0);
  assert.deepEqual(readdirSync(home),['.local']);
  const changed=join(home,'.local/share/faceboard-dev-pipeline-v1/dev-jobs/pipeline_fixture.py');
  writeFileSync(changed,'# changed by operator');
  assert.equal(run(home,'dev-pipeline','--apply').status,2);
  assert.equal(readFileSync(changed,'utf8'),'# changed by operator');
 }finally{rmSync(home,{recursive:true,force:true});}
});
test('optional local README worker install keeps old fixture commands and refuses conflicts',()=>{
 const home=mkdtempSync(join(tmpdir(),'faceboard-local-install-'));
 try {
  assert.match(run(home,'--help').stdout,/faceboard-setup dev-local/);
  assert.match(run(home,'dev-local').stdout,/No service is started/);
  assert.equal(run(home,'dev-local','--apply','extra').status,2);
  assert.deepEqual(readdirSync(home),[]);
  const existing=run(home,'dev-jobs','--apply');
  if(process.getuid()===0){assert.equal(run(home,'dev-local','--apply').status,2);return;}
  assert.equal(existing.status,0,existing.stderr);
  const oldPath=join(home,'.local/bin/faceboard-dev-job');
  const old=readFileSync(oldPath);
  const first=run(home,'dev-local','--apply');
  assert.equal(first.status,0,first.stderr);
  assert.deepEqual(readdirSync(join(home,'.local/bin')).sort(),[
   'faceboard-dev-job','faceboard-dev-job-worker','faceboard-dev-local-job','faceboard-dev-local-worker'
  ]);
  assert.deepEqual(readFileSync(oldPath),old);
  assert.equal(run(home,'dev-local','--apply').status,0);
  assert.deepEqual(readdirSync(home),['.local']);
  const bundle=join(home,'.local/share/faceboard-dev-local-v1');
  const changed=join(bundle,'dev-trial/trial.py');
  writeFileSync(changed,'# changed by operator');
  assert.equal(run(home,'dev-local','--apply').status,2);
  assert.equal(readFileSync(changed,'utf8'),'# changed by operator');
 }finally{rmSync(home,{recursive:true,force:true});}
});

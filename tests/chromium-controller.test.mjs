import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm,mkdir,copyFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
const src=new URL('../devices/surface-go2/pending/chromium-controller/faceboard-chromium.mjs',import.meta.url);
const repeats=Math.min(20,Math.max(1,Number(process.env.FACEBOARD_CONTROLLER_REPEAT)||1));
for(let i=0;i<repeats;i++)test('real Chromium two-tab/banner test '+(i+1), {timeout:90000}, async t=>{
  const text=await readFile(src,'utf8');
  assert.ok(text.includes('closeTarget(id,{pages,call})'));
  const chromium=process.env.CHROMIUM_PATH;
  assert.ok(chromium,'CHROMIUM_PATH is required');
  const home=await mkdtemp(join(tmpdir(),'faceboard-controller-'));
  const runtime=join(home,'runtime');await mkdir(runtime,{mode:0o700});
  const copy=join(home,'controller.mjs');
  // Only the test copy uses the test runner's installed Chromium.
  const portable=text.replaceAll("'/snap/bin/chromium'",JSON.stringify(chromium)).replaceAll("'--remote-debugging-pipe',","'--remote-debugging-pipe','--no-sandbox','--disable-dev-shm-usage',");
  await writeFile(copy,portable);
  for(const module of ['target-close.mjs','public-text.mjs','capability-server.mjs','manual-public.mjs','tab-catalog.mjs','manual-targets.mjs'])await copyFile(new URL('../devices/surface-go2/pending/chromium-controller/'+module,import.meta.url),join(home,module));
  const fixture=createServer((req,res)=>{res.writeHead(200,{'Content-Type':'text/html'});res.end('<!doctype html><title>Faceboard fixture</title><body>Home</body>');});
  fixture.listen(2525,'127.0.0.1');await once(fixture,'listening');
  t.after(async()=>{fixture.closeAllConnections();await new Promise(resolve=>fixture.close(resolve));await rm(home,{recursive:true,force:true});});
  const child=spawn(process.execPath,[copy,'--test'],{env:{...process.env,HOME:home,XDG_RUNTIME_DIR:runtime,XDG_CONFIG_HOME:join(home,'.config')},stdio:['ignore','pipe','pipe']});
  let stdout='',stderr='';child.stdout.on('data',d=>stdout+=d);child.stderr.on('data',d=>stderr+=d);
  t.after(()=>child.kill('SIGTERM'));
  const [code]=await once(child,'close');
  assert.equal(code,0,stdout+stderr.slice(-2000));
  assert.match(stdout,/LOADING_BANNER_AND_TAB_TEST=true/);
});
test('opt-in installer is idempotent and refuses to overwrite different controller',async t=>{
  const {execFile}=await import('node:child_process');
  const {promisify}=await import('node:util');
  const run=promisify(execFile);
  const home=await mkdtemp(join(tmpdir(),'faceboard-controller-install-'));
  t.after(()=>rm(home,{recursive:true,force:true}));
  const installer=new URL('../devices/surface-go2/pending/chromium-controller/install.sh',import.meta.url);
  const env={...process.env,HOME:home};
  await run('bash',[installer.pathname,'--dry-run'],{env});
  const dest=join(home,'.local/bin/faceboard-chromium.mjs');
  await assert.rejects(readFile(dest),{code:'ENOENT'});
  if(process.getuid()===0){await assert.rejects(run('bash',[installer.pathname,'--apply'],{env}));return;}
  await run('bash',[installer.pathname,'--apply'],{env});
  assert.deepEqual(await readFile(dest),await readFile(src));
  assert.ok((await readFile(join(home,'.local/bin/target-close.mjs'),'utf8')).includes('closeTarget'));
  await run('bash',[installer.pathname,'--apply'],{env});
  await writeFile(dest,'different');
  await assert.rejects(run('bash',[installer.pathname,'--apply'],{env}));
  assert.equal(await readFile(dest,'utf8'),'different');
});

test('explicit reviewed upgrade backs up the exact old controller; unknown source refused',async t=>{
  const {execFile}=await import('node:child_process');const {promisify}=await import('node:util');const run=promisify(execFile);
  const home=await mkdtemp(join(tmpdir(),'faceboard-controller-upgrade-'));t.after(()=>rm(home,{recursive:true,force:true}));
  const installer=new URL('../devices/surface-go2/pending/chromium-controller/install.sh',import.meta.url);
  const env={...process.env,HOME:home};const dest=join(home,'.local/bin/faceboard-chromium.mjs');await mkdir(join(home,'.local/bin'),{recursive:true});
  if(process.getuid()===0){await assert.rejects(run('bash',[installer.pathname,'--upgrade-reviewed'],{env}));return;}
  let original;
  if(process.env.CONTROLLER_BASELINE)original=await readFile(process.env.CONTROLLER_BASELINE);
  else original=(await run('git',['show','f0f060e4585f4116a31d2bb53fd3c2736d1e201a:devices/surface-go2/pending/chromium-controller/faceboard-chromium.mjs'],{encoding:'buffer'})).stdout;
  assert.equal(createHash('sha256').update(original).digest('hex'),'4830ea48317a15b1d00b8a480b16d72b2424cd994bfbde84b77cc69418b22f47');
  await writeFile(dest,'unknown');await assert.rejects(run('bash',[installer.pathname,'--upgrade-reviewed'],{env}));assert.equal(await readFile(dest,'utf8'),'unknown');
  await writeFile(dest,original);
  await assert.rejects(run('bash',[installer.pathname,'--apply'],{env}));
  const {stdout}=await run('bash',[installer.pathname,'--upgrade-reviewed'],{env});
  const backup=stdout.match(/Controller backup: (.*)/u)?.[1];assert.ok(backup);
  assert.deepEqual(await readFile(backup),original);assert.deepEqual(await readFile(dest),await readFile(src));
  assert.ok((await readFile(join(home,'.local/bin/capability-server.mjs'),'utf8')).includes('startCapabilityServer'));
});

test('reviewed upgrade accepts the shipped 0.1.11 controller and existing modules',async t=>{
 const {execFile}=await import('node:child_process');const {promisify}=await import('node:util');const run=promisify(execFile);
 const home=await mkdtemp(join(tmpdir(),'faceboard-controller-v011-'));t.after(()=>rm(home,{recursive:true,force:true}));
 const env={...process.env,HOME:home};const bin=join(home,'.local/bin');await mkdir(bin,{recursive:true});
 if(process.getuid()===0)return;
 const source='devices/surface-go2/pending/chromium-controller/';
 const get=async name=>process.env.CONTROLLER_V011?readFile(join(process.env.CONTROLLER_V011,name)):(await run('git',['show','d2f6fa3a9dc9999470c70d674b47fbde15c74c12:'+source+name],{encoding:'buffer'})).stdout;
 const prior=await get('faceboard-chromium.mjs');
 assert.equal(createHash('sha256').update(prior).digest('hex'),'5f1ce796d647b66d14549892f9695ece03f53189160b5483b49a6a3e09948c56');
 for(const f of ['faceboard-chromium.mjs','target-close.mjs','public-text.mjs','capability-server.mjs'])await writeFile(join(bin,f),await get(f));
 const installer=new URL('../devices/surface-go2/pending/chromium-controller/install.sh',import.meta.url);
 const {stdout}=await run('bash',[installer.pathname,'--upgrade-reviewed'],{env});
 assert.deepEqual(await readFile(stdout.match(/Controller backup: (.*)/u)[1]),prior);
 assert.deepEqual(await readFile(join(bin,'faceboard-chromium.mjs')),await readFile(src));
 assert.ok((await readFile(join(bin,'manual-public.mjs'),'utf8')).includes('manualPublic'));
});

test('reviewed upgrade replaces shipped 0.1.12 manual module and backs up both files',async t=>{
 const {execFile}=await import('node:child_process');const {promisify}=await import('node:util');const run=promisify(execFile);
 const home=await mkdtemp(join(tmpdir(),'faceboard-controller-v012-'));t.after(()=>rm(home,{recursive:true,force:true}));
 const env={...process.env,HOME:home};const bin=join(home,'.local/bin');await mkdir(bin,{recursive:true});
 if(process.getuid()===0)return;
 const source='devices/surface-go2/pending/chromium-controller/';
 const get=async name=>process.env.CONTROLLER_V012?readFile(join(process.env.CONTROLLER_V012,name)):(await run('git',['show','f2cf8e103ca09618916d8c39f3d048ccfded0986:'+source+name],{encoding:'buffer'})).stdout;
 const previous=await get('faceboard-chromium.mjs'),manual=await get('manual-public.mjs');
 assert.equal(createHash('sha256').update(previous).digest('hex'),'55edbf17e6b6f92ebf338acf42c8afe40db3076b0fa1ca29459f2b1f8f2c7ebd');
 for(const f of ['faceboard-chromium.mjs','target-close.mjs','public-text.mjs','capability-server.mjs','manual-public.mjs'])await writeFile(join(bin,f),await get(f));
 const installer=new URL('../devices/surface-go2/pending/chromium-controller/install.sh',import.meta.url);
 await assert.rejects(run('bash',[installer.pathname,'--apply'],{env}));
 const {stdout}=await run('bash',[installer.pathname,'--upgrade-reviewed'],{env});
 const backup=stdout.match(/Controller backup: (.*)/u)[1];
 assert.deepEqual(await readFile(backup),previous);
 assert.deepEqual(await readFile(join(backup,'../manual-public.mjs')),manual);
 assert.deepEqual(await readFile(join(bin,'faceboard-chromium.mjs')),await readFile(src));
 assert.deepEqual(await readFile(join(bin,'manual-public.mjs')),await readFile(new URL('../devices/surface-go2/pending/chromium-controller/manual-public.mjs',import.meta.url)));
});

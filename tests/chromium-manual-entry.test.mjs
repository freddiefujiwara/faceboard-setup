import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,writeFile,copyFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawn,execFile} from 'node:child_process';
import {once} from 'node:events';
import {createServer} from 'node:http';
import {promisify} from 'node:util';
const exec=promisify(execFile);
const src=new URL('../devices/surface-go2/pending/chromium-controller/',import.meta.url);
const helper=new URL('../common/capabilities/faceboard-capability',import.meta.url).pathname;
test('normal-mode controller CLI and helper through actual browser and Unix sockets',{timeout:90000},async t=>{
 const home=await mkdtemp(join(tmpdir(),'faceboard-manual-entry-')),runtime=join(home,'run'),config=join(home,'.config','faceboard');
 await mkdir(runtime,{mode:0o700});await mkdir(config,{recursive:true,mode:0o700});
 await writeFile(join(config,'kiosk-mode.json'),'{"kiosk":false}');
 await writeFile(join(config,'capabilities.json'),'{"version":1,"publicPages":["https://example.com/"],"tools":{"Secret":{"url":"https://example.com/?token=FIXTURE"}}}',{mode:0o600});
 const chromium=process.env.CHROMIUM_PATH;assert.ok(chromium);
 const controller=join(home,'controller.mjs');
 let text=await readFile(new URL('faceboard-chromium.mjs',src),'utf8');
 // Only portability and deterministic network fixtures in a private test copy.
 text=text.replaceAll("'/snap/bin/chromium'",JSON.stringify(chromium)).replaceAll("'--ozone-platform=wayland'","'--no-sandbox','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP example.com ~NOTFOUND, MAP example.org ~NOTFOUND'").replace("manualPublic,browserPipe }","manualPublic,fixturePipe as browserPipe }").replace("'./manual-public.mjs'","'./manual-fixtures.mjs'");
 text=text.replace("readAnonymousText(args)",`readAnonymousText({...args,fetch:async()=>({mime:"text/html",text:"<main><h1>Public fixture</h1></main>"})})`);
 await writeFile(controller,text);
 for(const module of ['target-close.mjs','public-text.mjs','manual-public.mjs','tab-catalog.mjs','manual-targets.mjs'])await copyFile(new URL(module,src),join(home,module));
 const catalogFile=join(home,'tab-catalog.mjs');
 await writeFile(catalogFile,(await readFile(catalogFile,'utf8')).replace('verify=resolvePublic','verify=async()=>\"93.184.216.1\"'));
 const capability=(await readFile(new URL('capability-server.mjs',src),'utf8')).replace('read=readAnonymousText','read=args=>readAnonymousText({...args,fetch:async()=>({mime:"text/html",text:"<main><h1>Public fixture</h1></main>"})})');
 await writeFile(join(home,'capability-server.mjs'),capability);
 await writeFile(join(home,'manual-fixtures.mjs'),`
import {browserPipe} from './manual-public.mjs';
export {manualPublic} from './manual-public.mjs';
export function fixturePipe(child,onEvent){
 const raw=browserPipe(child,m=>{onEvent(m);if(m.method==='Fetch.requestPaused')void raw('Fetch.fulfillRequest',{requestId:m.params.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/html'}],body:Buffer.from('<h1>Private browser fixture</h1>').toString('base64')},m.sessionId);});
 return async(method,params={},sessionId)=>{
  if(method==='Page.navigate'&&['https://example.com/','https://example.org/'].some(prefix=>params.url?.startsWith(prefix)))await raw('Fetch.enable',{patterns:[{urlPattern:'*'}]},sessionId);
  return raw(method,params,sessionId);
 };
}
`);
 const env={...process.env,HOME:home,XDG_RUNTIME_DIR:runtime,XDG_CONFIG_HOME:join(home,'.config')};
 const child=spawn(process.execPath,[controller],{env,stdio:['ignore','pipe','pipe']});
 let logs='';child.stdout.on('data',c=>logs+=c);child.stderr.on('data',()=>{});
 t.after(async()=>{if(child.exitCode===null&&child.signalCode===null){const closed=once(child,'close');child.kill('SIGTERM');await closed;}await rm(home,{recursive:true,force:true,maxRetries:10,retryDelay:100});});
 const run=async(...args)=>JSON.parse((await exec(helper,args,{env,timeout:10000})).stdout);
 let ready=false;
 for(let i=0;i<40&&!ready;i++){try{ready=(await run('discover')).readPublic;}catch{}await new Promise(r=>setTimeout(r,100));}
 assert.equal(ready,true,logs);
 assert.equal((await run('discover')).openRegistered,false);
 await assert.rejects(run('read-public'));
 await exec(process.execPath,[controller,'open','https://example.com/'],{env,timeout:20000});
 assert.deepEqual(await run('read-public'),{ok:true,text:'Public fixture'});
 child.kill('SIGUSR2');await new Promise(r=>setTimeout(r,500));await assert.rejects(run('read-public'));
 await exec(process.execPath,[controller,'open','https://example.com/'],{env,timeout:20000});
 assert.deepEqual(await run('read-public'),{ok:true,text:'Public fixture'});
 await exec(process.execPath,[controller,'open','https://example.com/?token=FIXTURE'],{env,timeout:20000});
 await assert.rejects(run('read-public'));
 await exec(process.execPath,[controller,'open','https://example.org/'],{env,timeout:20000});
 assert.deepEqual((await run('list-tabs')).tabs,[{number:1,host:'example.org'}]);
 assert.deepEqual(await run('select-tab','1'),{ok:true,focused:1});
 assert.ok(!logs.includes('FIXTURE'));
 assert.ok(!logs.includes('example.org'));
});

test('normal mode tab focus: actual browser, existing home and newly opened local search tab',{timeout:90000},async t=>{
 const home=await mkdtemp(join(tmpdir(),'faceboard-manual-focus-')),runtime=join(home,'run'),config=join(home,'.config','faceboard');
 await mkdir(runtime,{mode:0o700});await mkdir(config,{recursive:true,mode:0o700});
 await writeFile(join(config,'kiosk-mode.json'),'{"kiosk":false}');
 const chromium=process.env.CHROMIUM_PATH;assert.ok(chromium);
 const controller=join(home,'controller.mjs');
 let text=await readFile(new URL('faceboard-chromium.mjs',src),'utf8');
 text=text.replaceAll("'/snap/bin/chromium'",JSON.stringify(chromium)).replaceAll("'--ozone-platform=wayland'", "'--no-sandbox','--disable-dev-shm-usage','--no-proxy-server'"+(process.env.MANUAL_HEADFUL?'':",'--headless'"));
 await writeFile(controller,text);
 for(const module of ['target-close.mjs','public-text.mjs','capability-server.mjs','manual-public.mjs','tab-catalog.mjs','manual-targets.mjs'])await copyFile(new URL(module,src),join(home,module));
 const visibility=new Map(),loads=new Map();
 const fixture=createServer((req,res)=>{
   const url=new URL(req.url,'http://127.0.0.1');
   if(url.pathname==='/visibility'){
     visibility.set(url.searchParams.get('tab'),url.searchParams.get('visible')==='true');
     res.writeHead(204,{'Cache-Control':'no-store'});res.end();return;
   }
   if(!['/','/search/fixture'].includes(url.pathname)){res.writeHead(404);res.end();return;}
   const name=url.pathname==='/'?'home':'external';
   loads.set(name,(loads.get(name)||0)+1);
   res.writeHead(200,{'Content-Type':'text/html','Cache-Control':'no-store'});
   res.end('<!doctype html><title>'+name+'</title><h1>'+name+'</h1><script>const report=()=>fetch("/visibility?tab='+name+'&visible="+(document.visibilityState==="visible"),{cache:"no-store"}).catch(()=>{});setInterval(report,100);document.addEventListener("visibilitychange",report);report();</script>');
 });
 fixture.listen(2525,'127.0.0.1');await once(fixture,'listening');
 const env={...process.env,HOME:home,XDG_RUNTIME_DIR:runtime,XDG_CONFIG_HOME:join(home,'.config')};
 const child=spawn(process.execPath,[controller],{env,stdio:['ignore','pipe','pipe']});
 let logs='';child.stdout.on('data',c=>logs+=c);child.stderr.on('data',c=>logs+=c);
 t.after(async()=>{if(child.exitCode===null&&child.signalCode===null){const closed=once(child,'close');child.kill('SIGTERM');await closed;}fixture.closeAllConnections();await new Promise(resolve=>fixture.close(resolve));await rm(home,{recursive:true,force:true,maxRetries:10,retryDelay:100});});
 const focus=new URL('../devices/surface-go2/pending/tab-focus/surface-web-focus',import.meta.url).pathname;
 const until=async fn=>{for(let i=0;i<100;i++){if(await fn())return;await new Promise(r=>setTimeout(r,100));}throw Error('Timed out: '+logs.slice(-1500));};
 await until(()=>visibility.get('home')===true);
 await exec(focus,['home'],{env,timeout:5000});
 await exec(process.execPath,[controller,'open','http://127.0.0.1:2525/'],{env,timeout:20000});
 await assert.rejects(exec(focus,['external'],{env,timeout:5000}));
 await exec(process.execPath,[controller,'open','http://127.0.0.1:2525/search/fixture'],{env,timeout:20000});
 await until(()=>visibility.get('external')===true);
 await exec(focus,['home'],{env,timeout:5000});
 await until(()=>visibility.get('home')===true&&visibility.get('external')===false);
 await exec(focus,['external'],{env,timeout:5000});
 await until(()=>visibility.get('external')===true&&visibility.get('home')===false);
 await exec(focus,['home'],{env,timeout:5000});
 await until(()=>visibility.get('home')===true&&visibility.get('external')===false);
 assert.equal(loads.get('home'),1);assert.equal(loads.get('external'),1);
 // The private local search page can be focused but is never registered for content reading.
 await assert.rejects(exec(helper,['read-public'],{env,timeout:10000}));
 assert.ok(!logs.includes('/search/fixture'));
});

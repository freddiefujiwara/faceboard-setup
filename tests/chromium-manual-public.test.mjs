import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {browserPipe,manualPublic} from '../devices/surface-go2/pending/chromium-controller/manual-public.mjs';
import {handleCapability} from '../devices/surface-go2/pending/chromium-controller/capability-server.mjs';
import {readAnonymousText} from '../devices/surface-go2/pending/chromium-controller/public-text.mjs';
const url='https://example.com/',other='https://example.com/other',magic='https://example.com/?secret=FIXTURE';
test('manual browser tracks only explicitly opened public tab, never authentic DOM',{timeout:90000},async t=>{
 const profile=await mkdtemp(join(tmpdir(),'faceboard-manual-'));
 const chromium=process.env.CHROMIUM_PATH;assert.ok(chromium);
 const child=spawn(chromium,['--remote-debugging-pipe',...(process.env.MANUAL_HEADFUL?[]:['--headless']),'--no-sandbox','--disable-dev-shm-usage','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']});
 let tracker;
 const rawCall=browserPipe(child,m=>{
   tracker?.event(m);
   if(m.method==='Fetch.requestPaused')void rawCall('Fetch.fulfillRequest',{requestId:m.params.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/html'}],body:Buffer.from('<h1>Private browser fixture</h1>').toString('base64')},m.sessionId);
 });
 const call=async(method,params={},sessionId)=>{
   if(method!=='Target.createTarget'||!params.url?.startsWith('https://example.com'))return rawCall(method,params,sessionId);
   // Test transport only: real Chromium commits the exact HTTPS URL via
   // interception, with no network or authenticated response involved.
   const result=await rawCall('Target.createTarget',{...params,url:'about:blank'});
   const {sessionId:sid}=await rawCall('Target.attachToTarget',{targetId:result.targetId,flatten:true});
   await rawCall('Fetch.enable',{patterns:[{urlPattern:'*'}]},sid);
   await rawCall('Page.navigate',{url:params.url},sid);
   return result;
 };
 t.after(async()=>{child.kill();await new Promise(r=>child.once('close',r));await rm(profile,{recursive:true,force:true});});
 const config={publicPages:[url],tools:{Secret:{url:magic}}};
 tracker=manualPublic({call,config:()=>config});
 await call('Target.setDiscoverTargets',{discover:true});
 const privateTarget=(await call('Target.createTarget',{url:'data:text/html,<h1>Private session</h1>'})).targetId;
 assert.equal(await tracker.snapshot(),null);
 await assert.rejects(tracker.open(magic));await assert.rejects(tracker.open(other));
 await tracker.open(url);
 const active=await tracker.snapshot();assert.ok(active);
 const context={config,snapshot:tracker.snapshot,call,read:args=>readAnonymousText({...args,fetch:async()=>({mime:'text/html',text:'<main><h1>Public only</h1><form><input value="PRIVATE"></form></main>'})})};
 const request={version:1,operation:'read_public'};
 assert.equal((await handleCapability(request,context)).text,'Public only');
 if(process.env.MANUAL_HEADFUL){
   await call('Target.activateTarget',{targetId:privateTarget});
   await new Promise(r=>setTimeout(r,150));
   assert.equal(await tracker.snapshot(),null);
   await call('Target.activateTarget',{targetId:active.id});
   await new Promise(r=>setTimeout(r,150));
   assert.ok(await tracker.snapshot());
 }
 // Navigate during the anonymous fetch; the final snapshot refuses it.
 const {sessionId}=await call('Target.attachToTarget',{targetId:active.id,flatten:true});
 await assert.rejects(handleCapability(request,{...context,read:async()=>{await call('Page.navigate',{url:other},sessionId);await new Promise(r=>setTimeout(r,250));return 'public';}}));
 assert.equal(await tracker.snapshot(),null);
 await tracker.open(url);const next=await tracker.snapshot();assert.ok(next);
 await assert.rejects(handleCapability(request,{...context,read:args=>readAnonymousText({...args,fetch:async()=>({mime:'text/html',text:'<form><input type="password"></form>'})})}));
 await call('Target.closeTarget',{targetId:next.id});assert.equal(await tracker.snapshot(),null);
});

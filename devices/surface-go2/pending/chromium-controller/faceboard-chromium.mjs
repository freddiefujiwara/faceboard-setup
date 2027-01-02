import { spawn } from 'node:child_process';
import { createServer, createConnection } from 'node:net';
import { createServer as httpServer } from 'node:http';
import { chmodSync, mkdirSync, rmSync, readFileSync, existsSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { closeTarget } from './target-close.mjs';
import { startCapabilityServer,localConfig } from './capability-server.mjs';
import { readAnonymousText } from './public-text.mjs';
import { manualPublic,browserPipe } from './manual-public.mjs';
import {tabCatalog} from './tab-catalog.mjs';
import {chooseHome,isFaceboardHome,openManualTarget} from './manual-targets.mjs';
const home=process.env.HOME,runtime=process.env.XDG_RUNTIME_DIR,start='http://127.0.0.1:2525/';
const test=process.argv.includes('--test'),sock=join(runtime,'faceboard-chromium.sock');
function urlOf(value){const u=new URL(value);if(!['https:','http:'].includes(u.protocol)||u.username||u.password)throw Error('Invalid URL');return u.href;}
if(process.argv[2]==='open'){
 const url=urlOf(process.argv[3]);const c=createConnection(sock);c.setTimeout(45000);c.on('connect',()=>c.end(url+'\n'));c.on('data',d=>{const result=d.toString().trim();console.log(result);if(result!=='OK')process.exitCode=1;});c.on('error',()=>{console.error('Kiosk unavailable');process.exitCode=1;});c.on('timeout',()=>{c.destroy();process.exitCode=1;});
}else{
 const profile=join(home,'snap/chromium/common',test?'faceboard-two-tab-test':'faceboard-kiosk');mkdirSync(profile,{recursive:true,mode:0o700});
 // faceboard-settings-mode-v1
 const modePath=join(process.env.XDG_CONFIG_HOME||join(home,'.config'),'faceboard','kiosk-mode.json');
 let kiosk=true;try{const mode=JSON.parse(readFileSync(modePath,'utf8'));if(typeof mode?.kiosk==='boolean')kiosk=mode.kiosk;}catch{}
 if(!test&&!kiosk){
 const manualProfile=join(home,'snap/chromium/common','faceboard-manual');
 const defaultProfile=join(manualProfile,'Default');mkdirSync(defaultProfile,{recursive:true,mode:0o700});
 const preferences=join(defaultProfile,'Preferences');try{const pref=existsSync(preferences)?JSON.parse(readFileSync(preferences,'utf8')):{};pref.browser={...(pref.browser||{}),custom_chrome_frame:false,show_home_button:true};pref.homepage=start;pref.homepage_is_newtabpage=false;writeFileSync(preferences,JSON.stringify(pref),{mode:0o600});}catch{}
 rmSync(sock,{force:true});process.umask(0o077);
 const idle=setInterval(()=>{},60000);let shuttingDown=false,manual=null,manualCall=null,tracker=null,manualAvailable=false,manualReady=Promise.resolve(false);
 const manualArgs=['--remote-debugging-port=0','--user-data-dir='+manualProfile,'--ozone-platform=wayland','--no-first-run','--no-default-browser-check'];
 let queue=Promise.resolve();
 const config=()=>localConfig(home);
 const diagnose=code=>console.log("MANUAL_PUBLIC_"+code);
 const call=(...args)=>{if(!manualCall)throw Error('Browser unavailable');return manualCall(...args);};
 // Focus only the exact Faceboard home or a tab opened by this controller.
 // Target metadata stays local: this does not register the page for reading,
 // return a page URL, inspect its contents, close a tab or navigate on focus.
 let manualHomeId=null,manualExternalId=null;
 async function manualPages(){
   if(!await manualReady||!manualCall){diagnose('PIPE_UNAVAILABLE');throw Error('Browser unavailable');}
   return (await call('Target.getTargets')).targetInfos.filter(t=>t.type==='page');
 }
 const catalog=tabCatalog({pages:manualPages,activate:targetId=>call('Target.activateTarget',{targetId}),registered:()=>Object.values(config().tools||{}).map(x=>x?.url),diagnose});
 async function focusManual(command){
   const pages=await manualPages();let targetId;
   if(command==='FOCUS_HOME'){
     targetId=chooseHome(pages,manualHomeId,start);
     if(!targetId){diagnose('HOME_MISSING');throw Error('Faceboard tab unavailable');}
     manualHomeId=targetId;
   }else{
     targetId=pages.find(t=>t.targetId===manualExternalId)?.targetId;
     if(!targetId||targetId===manualHomeId){diagnose('EXTERNAL_MISSING');throw Error('External tab unavailable');}
   }
   await call('Target.activateTarget',{targetId});
   diagnose(command==='FOCUS_HOME'?'HOME_FOCUSED':'EXTERNAL_FOCUSED');
 }
 async function rememberManualExternal(url,before){
   manualExternalId=null;
   if(url===start||!before)return;
   // The normal-mode opener still uses its existing authorized public
   // tracker or Chromium CLI. Recognize only one newly created exact target.
   for(let i=0;i<15;i++){
     const matches=(await manualPages()).filter(t=>!before.has(t.targetId)&&t.url===url);
     if(matches.length===1){manualExternalId=matches[0].targetId;await catalog.remember(manualExternalId,url);return;}
     if(matches.length>1){diagnose('TARGET_AMBIGUOUS');return;}
     await new Promise(r=>setTimeout(r,100));
   }
   diagnose('TARGET_UNCONFIRMED');
 }
 const manualServer=createServer({allowHalfOpen:true},c=>{let data='';c.setTimeout(5000,()=>c.destroy());c.on('error',()=>{});c.on('data',d=>{data+=d;if(data.length>8192)c.destroy();});c.on('end',()=>{if(c.destroyed)return;c.setTimeout(0);queue=queue.catch(()=>{}).then(async()=>{
   try{
     const command=data.trim();
     if(command==='FOCUS_HOME'||command==='FOCUS_EXTERNAL'){
       try{await focusManual(command);c.end('OK\n');}catch{diagnose(command==='FOCUS_HOME'?'HOME_FOCUS_FAILED':'EXTERNAL_FOCUS_FAILED');c.end('ERROR\n');}
       return;
     }
     const url=urlOf(command);let approved=false;
     if(!manual)launchManual(start);
     if(!await manualReady||!manualCall){diagnose('PIPE_UNAVAILABLE');throw Error('Browser unavailable');}
     // A request to open home should reuse an existing local home (including
     // duplicates), rather than create a further duplicate via Chromium CLI.
     if(isFaceboardHome(url,start)){
       const existing=chooseHome(await manualPages(),manualHomeId,start);
       if(existing){await focusManual('FOCUS_HOME');c.end('OK\n');return;}
       manualHomeId=await openManualTarget(url,{call,pages:manualPages,diagnose});
       if(!manualHomeId)throw Error('Faceboard tab unavailable');
     }else{
       const before=new Set((await manualPages()).map(t=>t.targetId));
       manualExternalId=null;
       try{manualPublic({call,config}).approved(url);approved=true;}catch{}
       if(approved){
         if(!tracker)throw Error('Browser unavailable');
         await tracker.open(url);
         await rememberManualExternal(url,before);
       }else{
         tracker?.clear();
         manualExternalId=await openManualTarget(url,{call,pages:manualPages,diagnose});
         if(manualExternalId)await catalog.remember(manualExternalId,url);
       }
       if(!manualExternalId)throw Error('External target unavailable');
     }
     console.log('MANUAL_TAB_OPENED');c.end('OK\n');
   }catch{tracker?.clear();c.end('ERROR\n');}
 });});});
 manualServer.listen(sock);
 // The normal browser profile remains unchanged. Only the primary
 // controller-owned browser gets a local debugging pipe plus a random
 // loopback DevTools port (port 0) discovered via DevToolsActivePort
 // by the faceboard server; no fixed TCP port is exposed.
 function launchManual(url){const child=spawn('/snap/bin/chromium',['--remote-debugging-pipe',...manualArgs,url],{stdio:['ignore','ignore','inherit','pipe','pipe']});manual=child;
 manualCall=browserPipe(child,message=>{
   tracker?.event(message);
   if(message.method==='Target.targetInfoChanged'){const t=message.params?.targetInfo;if(t)catalog.changed(t.targetId,t.url);}
   if(message.method==='Target.targetDestroyed')catalog.forget(message.params?.targetId);
   if(message.method==='Target.targetDestroyed'){
     if(message.params?.targetId===manualExternalId)manualExternalId=null;
     if(message.params?.targetId===manualHomeId)manualHomeId=null;
   }
 });tracker=manualPublic({call,config,diagnose});const owned=tracker;manualAvailable=false;manualReady=manualCall('Browser.getVersion').then(()=>manualCall('Target.setDiscoverTargets',{discover:true})).then(async()=>{manualAvailable=manual===child&&tracker===owned;if(manualAvailable){diagnose('PIPE_READY');const pages=(await call('Target.getTargets')).targetInfos;manualHomeId=chooseHome(pages,manualHomeId,start);}return manualAvailable;}).catch(()=>{if(tracker===owned){tracker=null;manualAvailable=false;}return false;});console.log('MANUAL_BROWSER_LAUNCHED');
 child.once('error',()=>{if(manual===child){manual=null;manualCall=null;tracker=null;manualAvailable=false;}clearInterval(idle);process.exit(1);});
 child.once('exit',()=>{if(manual===child){tracker?.clear();catalog.clear();manualHomeId=null;manualExternalId=null;manual=null;manualCall=null;tracker=null;manualAvailable=false;}if(shuttingDown)process.exit(0);console.log('MANUAL_BROWSER_CLOSED');});}
 try{
   const capability=startCapabilityServer(runtime,{config:()=>{const c=config();return {...c,tools:{},publicPages:manualAvailable?c.publicPages:undefined};},snapshot:()=>tracker?.snapshot(),tabs:()=>manualAvailable?catalog:null,publicBrowse:()=>{const c=config();return manualAvailable&&c.version===1?c:null;},call,read:async args=>{try{return await readAnonymousText(args);}catch{diagnose("ANON_FAILED");throw Error("Public read unavailable");}},open:async()=>{throw Error('Not available in manual mode');}});
   capability.on('error',()=>{});
 }catch{}
 launchManual(start);
 const stop=()=>{if(shuttingDown)return;shuttingDown=true;clearInterval(idle);if(manual)manual.kill('SIGTERM');else process.exit(0);};
 process.once('SIGTERM',stop);process.once('SIGINT',stop);
 process.on('SIGUSR2',()=>{if(shuttingDown)return;tracker?.clear();manualExternalId=null;if(!manual){launchManual('about:blank');return;}const child=spawn('/snap/bin/chromium',[...manualArgs,'--new-window','about:blank'],{stdio:'ignore'});child.on('error',()=>{});});
 await new Promise(()=>{});
 }
 const launchT=Date.now();const child=spawn('/snap/bin/chromium',['--remote-debugging-pipe','--remote-debugging-port=0','--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-session-crashed-bubble','--overscroll-history-navigation=0','--disable-features=OverscrollHistoryNavigation,TouchpadOverscrollHistoryNavigation',...(test?['--headless']:[...(kiosk?['--kiosk']:[]),'--ozone-platform=wayland']),test?'about:blank':start],{stdio:['ignore','ignore','inherit','pipe','pipe']});
 let buffer='',id=0;const pending=new Map(),listeners=new Set();
 function call(method,params={},sessionId){return new Promise((resolve,reject)=>{const i=++id;const timer=setTimeout(()=>{pending.delete(i);reject(Error('CDP timeout: '+method));},45000);pending.set(i,{resolve,reject,timer});child.stdio[3].write(JSON.stringify({id:i,method,params,...(sessionId?{sessionId}:{})})+'\0');});}
 child.stdio[4].on('data',chunk=>{buffer+=chunk.toString();let n;while((n=buffer.indexOf('\0'))>=0){const raw=buffer.slice(0,n);buffer=buffer.slice(n+1);try{const m=JSON.parse(raw);const p=pending.get(m.id);if(p){pending.delete(m.id);clearTimeout(p.timer);if(m.error)p.reject(Error(m.error.message));else p.resolve(m.result);}else for(const f of listeners)f(m);}catch{}}});
 child.stdio[3].on('error',()=>{});child.on('error',()=>process.exit(1));child.on('exit',code=>process.exit(code||1));for(const s of ['SIGTERM','SIGINT'])process.on(s,()=>{child.kill();process.exit(0);});
 async function pages(){return (await call('Target.getTargets')).targetInfos.filter(t=>t.type==='page');}
 async function close(id){await closeTarget(id,{pages,call});}
 async function load(targetId,url){const {sessionId}=await call('Target.attachToTarget',{targetId,flatten:true});await call('Page.enable',{},sessionId);await call('Page.setLifecycleEventsEnabled',{enabled:true},sessionId);let events=[],check=()=>{};const listener=m=>{if(m.sessionId===sessionId&&m.method==='Page.lifecycleEvent'&&m.params.name==='DOMContentLoaded'){events.push(m.params);check();}};listeners.add(listener);
 try{const result=await call('Page.navigate',{url:urlOf(url)},sessionId);if(result.errorText)throw Error('Navigation failed');if(result.loaderId)await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Page preparation timeout')),20000);check=()=>{if(events.some(e=>e.loaderId===result.loaderId&&e.frameId===result.frameId)){clearTimeout(timer);resolve();}};check();});}finally{listeners.delete(listener);}}
 try{await call('Browser.getVersion');console.log('BROWSER_READY_MS',Date.now()-launchT);let list=await pages();if(!list.length){await call('Target.createTarget',{url:'about:blank'});list=await pages();}const homeId=list[0].targetId;for(const p of list.slice(1))await close(p.targetId);const bootSession=(await call('Target.attachToTarget',{targetId:homeId,flatten:true})).sessionId;const bootDoc=await call('Runtime.evaluate',{expression:'({url:location.href,ready:document.readyState})',returnByValue:true},bootSession).catch(()=>null);const loaded=bootDoc?.result?.value;if(loaded?.url!==start||!['interactive','complete'].includes(loaded?.ready))await load(homeId,start);console.log('HOME_READY_MS',Date.now()-launchT);await call('Target.activateTarget',{targetId:homeId});let externalId=null,privateExternal=false;
 const {sessionId:homeSession}=await call('Target.attachToTarget',{targetId:homeId,flatten:true});
 const kioskStyle='('+function(origin){if(location.origin!==origin)return;const apply=()=>{if(document.getElementById('faceboard-kiosk-style'))return;const e=document.createElement('style');e.id='faceboard-kiosk-style';e.textContent='html,body{overscroll-behavior-x:none!important}';document.documentElement.append(e);};if(document.documentElement)apply();else addEventListener('DOMContentLoaded',apply,{once:true});}.toString()+')('+JSON.stringify(new URL(start).origin)+')';await call('Page.addScriptToEvaluateOnNewDocument',{source:kioskStyle},homeSession);await call('Runtime.evaluate',{expression:kioskStyle,returnByValue:true},homeSession);
 async function banner(message){const {targetInfo}=await call('Target.getTargetInfo',{targetId:homeId});if(new URL(targetInfo.url).origin!==new URL(start).origin)return;const expression='('+function(text){let e=document.getElementById('faceboard-navigation-status');if(!text){e?.remove();return;}if(!e){e=document.createElement('div');e.id='faceboard-navigation-status';e.setAttribute('role','status');e.setAttribute('aria-live','polite');Object.assign(e.style,{position:'fixed',top:'22px',left:'50%',transform:'translateX(-50%)',zIndex:'2147483647',pointerEvents:'none',color:'#F8FAFA',background:'#526D7D',padding:'9px 18px',borderRadius:'20px',font:'600 clamp(16px,2vw,24px) system-ui, sans-serif',boxShadow:'0 3px 10px #0002',whiteSpace:'nowrap'});document.body.append(e);}e.textContent=text;}.toString()+')('+JSON.stringify(message)+')';await call('Runtime.evaluate',{expression,returnByValue:true},homeSession);}

 let focusGeneration=0; async function go(value,registered=false){const url=urlOf(value);privateExternal=true;const generation=++focusGeneration;await call('Target.activateTarget',{targetId:homeId});if(externalId){await close(externalId);externalId=null;}for(const p of await pages())if(p.targetId!==homeId)await close(p.targetId);await banner('');if(url===start)return;await banner('ページを準備しています…');const {targetId}=await call('Target.createTarget',{url:'about:blank',background:true});externalId=targetId;try{await load(targetId,url);await banner('');if(generation===focusGeneration)await call('Target.activateTarget',{targetId});privateExternal=registered;for(const p of await pages())if(![homeId,externalId].includes(p.targetId))await close(p.targetId);}catch(e){await close(targetId);externalId=null;await call('Target.activateTarget',{targetId:homeId});await banner('');throw e;}}
 if(test){const fixture=httpServer((req,res)=>setTimeout(()=>{res.writeHead(200,{'Content-Type':'text/html'});res.end('<h1>Ready</h1>');},1800));await new Promise(r=>fixture.listen(0,'127.0.0.1',r));const t=Date.now();const moving=go('http://127.0.0.1:'+fixture.address().port+'/');let bannerVisible=false;for(let n=0;n<20&&!bannerVisible;n++){await new Promise(r=>setTimeout(r,50));const seen=await call('Runtime.evaluate',{expression:"!!document.getElementById('faceboard-navigation-status')",returnByValue:true},homeSession);bannerVisible=seen.result.value;}await moving;const hidden=!(await call('Runtime.evaluate',{expression:"!!document.getElementById('faceboard-navigation-status')",returnByValue:true},homeSession)).result.value;const twice=await pages();const loaded=bannerVisible&&hidden&&Date.now()-t>=1700&&twice.length===2&&twice.some(p=>p.targetId===homeId)&&twice.some(p=>p.targetId===externalId);await go(start);const once=await pages();const publicFixture={url:'https://example.com/',allowed:['https://example.com/'],registered:[],call,fetch:async()=>({mime:'text/html',text:'<main><h1>Visible</h1><p hidden>Hidden</p><form><input value="Secret"></form><script>bad()</script><p>Public article</p></main>'})};
const parsed=await readAnonymousText(publicFixture);let loginRejected=false;try{await readAnonymousText({...publicFixture,fetch:async()=>({mime:'text/html',text:'<form><input type="password"></form>'})});}catch{loginRejected=true;}
const passed=loaded&&once.length===1&&once[0].targetId===homeId&&parsed==='Visible Public article'&&loginRejected;console.log('LOADING_BANNER_AND_TAB_TEST='+passed);fixture.close();child.kill();process.exit(passed?0:1);}
 // Show the OSK for editable fields without competing with Fcitx's Wayland input method.
 let oskVisible=null, oskBusy=false, oskTarget=null, oskSession=null;
 function setOsk(visible){if(visible===oskVisible)return;oskVisible=visible;const p=spawn('/usr/bin/systemctl',['--user','kill','--kill-whom=main','--signal='+(visible?'SIGUSR2':'SIGUSR1'),'surface-osk.service'],{stdio:'ignore'});p.on('error',()=>{oskVisible=null;});p.on('exit',code=>{if(code!==0)oskVisible=null;});}
 const editableExpression=`(()=>{if(document.visibilityState!=='visible'||!document.hasFocus())return false;let e=document.activeElement;for(let i=0;e&&i<10;i++){if(e.shadowRoot?.activeElement){e=e.shadowRoot.activeElement;continue;}if(e.tagName==='IFRAME'){try{if(e.contentDocument?.activeElement){e=e.contentDocument.activeElement;continue;}}catch{}return true;}break;}if(!e||e.disabled||e.readOnly||e.inputMode==='none')return false;if(e.isContentEditable||e.tagName==='TEXTAREA')return true;if(e.tagName!=='INPUT')return false;return !['button','submit','reset','checkbox','radio','range','color','file','image','hidden'].includes(e.type);})()`;
 let oskNoFocusSince=0; function updateOsk(visible){if(visible){oskNoFocusSince=0;setOsk(true);}else{if(!oskNoFocusSince)oskNoFocusSince=Date.now();if(Date.now()-oskNoFocusSince>=1000)setOsk(false);}} async function pollOsk(){if(oskBusy)return;oskBusy=true;try{let visible=false;for(const id of [homeId,externalId].filter(Boolean)){let sid=homeSession;if(id!==homeId){if(oskTarget!==id){const s=await call('Target.attachToTarget',{targetId:id,flatten:true});oskSession=s.sessionId;oskTarget=id;}sid=oskSession;}const res=await call('Runtime.evaluate',{expression:editableExpression,returnByValue:true},sid);if(res.result?.value===true){visible=true;break;}}updateOsk(visible);}catch{updateOsk(false);}finally{oskBusy=false;}}
 setInterval(pollOsk,400);void pollOsk();
 rmSync(sock,{force:true});process.umask(0o077);let queue=Promise.resolve();const server=createServer({allowHalfOpen:true},c=>{let data='';c.setTimeout(5000,()=>c.destroy());c.on('data',d=>{data+=d.toString();if(data.length>8192)c.destroy();});c.on('error',()=>{});c.on('end',()=>{if(c.destroyed)return;c.setTimeout(0);const command=data.trim();if(command==='FOCUS_HOME'){focusGeneration++;call('Target.activateTarget',{targetId:homeId}).then(()=>c.end('OK\n')).catch(()=>c.end('ERROR\n'));return;}queue=queue.catch(()=>{}).then(async()=>{try{if(command==='FOCUS_EXTERNAL'){if(!externalId)throw Error('No page');focusGeneration++;await call('Target.activateTarget',{targetId:externalId});}else await go(command);c.end('OK\n');}catch{c.end('ERROR\n');}});});});server.listen(sock,()=>{chmodSync(sock,0o600);console.log('TWO_TAB_READY');});
 // Optional, isolated capability endpoint; the established socket is unchanged.
 try{
   const snapshot=async()=>{if(!externalId||privateExternal)return null;
     const id=externalId,generation=focusGeneration;
     const {sessionId}=await call('Target.attachToTarget',{targetId:id,flatten:true});
     const result=await call('Runtime.evaluate',{expression:'({url:location.href,visible:document.visibilityState==="visible"&&document.hasFocus()})',returnByValue:true},sessionId);
     const value=result.result?.value;
     if(id!==externalId||generation!==focusGeneration||!value?.visible)return null;
     return {id,generation,url:value.url,plain:true};
   };
   const capability=startCapabilityServer(runtime,{config:()=>localConfig(home),snapshot,call,open:url=>{
     const pending=queue.catch(()=>{}).then(()=>go(url,true));queue=pending;return pending;
   }});
   capability.on('error',()=>{});
 }catch{/* Optional capability remains unavailable. Existing browser is unchanged. */}
 }catch(e){console.error(e.message);child.kill();process.exit(1);}
}
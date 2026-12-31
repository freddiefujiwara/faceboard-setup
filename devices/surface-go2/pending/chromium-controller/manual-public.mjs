import {publicURL} from './public-text.mjs';

// Only the target explicitly opened by the Faceboard helper is eligible.
// Browser metadata plus a fresh isolated-world focus check, never page DOM.
export function manualPublic({call,config}) {
  let active=null,generation=0;
  function clear(){active=null;generation++;}
  async function metadata(id){
    const {sessionId}=await call('Target.attachToTarget',{targetId:id,flatten:true});
    try{
      const {frameTree}=await call('Page.getFrameTree',{},sessionId);
      const frame=frameTree.frame;
      const {executionContextId}=await call('Page.createIsolatedWorld',{frameId:frame.id,worldName:'faceboard-public-focus'},sessionId);
      const response=await call('Runtime.evaluate',{contextId:executionContextId,expression:'document.visibilityState === "visible" && document.hasFocus()',returnByValue:true},sessionId);
      return {url:frame.url,loader:frame.loaderId,focused:response.result?.value===true};
    }finally{await call('Target.detachFromTarget',{sessionId}).catch(()=>{});}
  }
  function approved(value){
    const conf=config();
    return publicURL(value,conf.publicPages,Object.values(conf.tools||{}).map(x=>x?.url)).href;
  }
  async function open(value){
    clear();const url=approved(value),current=generation;
    const {targetId}=await call('Target.createTarget',{url});
    await call('Target.activateTarget',{targetId});
    // Capture the first committed exact URL and its loader. A redirect or
    // unavailable browser is not mistaken for a trusted current page.
    for(let i=0;i<40&&current===generation;i++){
      const state=await metadata(targetId);
      if(state.url===url&&state.loader&&state.focused){active={id:targetId,url,loader:state.loader,generation:current};return;}
      if(state.url!=='about:blank'&&state.url!==url)return;
      await new Promise(r=>setTimeout(r,100));
    }
  }
  async function snapshot(){
    const state=active;if(!state)return null;
    try{
      approved(state.url);
      const now=await metadata(state.id);
      if(active!==state||now.url!==state.url||now.loader!==state.loader){clear();return null;}
      if(!now.focused)return null;
      return {...state,plain:true};
    }catch{clear();return null;}
  }
  function event(message){
    if(!active)return;
    if(message.method==='Target.targetDestroyed'&&message.params.targetId===active.id)clear();
    if(message.method==='Target.targetInfoChanged'&&message.params.targetInfo.targetId===active.id&&message.params.targetInfo.url!==active.url)clear();
  }
  return {clear,open,snapshot,approved,event};
}

// Chromium remote-debugging-pipe is process-private, never a listening port.
export function browserPipe(child,onEvent=()=>{}){
  let buffer='',seq=0;const pending=new Map();
  function fail(){for(const p of pending.values()){clearTimeout(p.timer);p.reject(Error('Browser unavailable'));}pending.clear();}
  child.once('exit',fail);child.once('error',fail);
  child.stdio[3].on('error',fail);child.stdio[4].on('error',fail);
  child.stdio[4].on('data',chunk=>{
    buffer+=chunk.toString();let pos;
    while((pos=buffer.indexOf('\0'))>=0){
      const raw=buffer.slice(0,pos);buffer=buffer.slice(pos+1);
      try{const m=JSON.parse(raw),p=pending.get(m.id);if(!p){if(m.method)onEvent(m);continue;}pending.delete(m.id);clearTimeout(p.timer);if(m.error)p.reject(Error('Browser command failed'));else p.resolve(m.result);}catch{}
    }
  });
  return (method,params={},sessionId)=>new Promise((resolve,reject)=>{
    if(child.exitCode!==null||!child.stdio[3].writable)return reject(Error('Browser unavailable'));
    const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('Browser unavailable'));},5000);
    pending.set(id,{resolve,reject,timer});
    child.stdio[3].write(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})})+'\0');
  });
}

// Anonymous, exact-public-URL reads. No browser cookie/profile access.
import {lookup as dnsLookup} from 'node:dns/promises';
import {isIP} from 'node:net';
import {request as httpsRequest} from 'node:https';
const MAX_BYTES=256*1024;
export function publicURL(value,allowed,registered=[]){
  if(typeof value!=='string'||value.length>2048||!Array.isArray(allowed)||/[\s\\\x00-\x1f\x7f]/u.test(value))throw Error('Public URL required');
  const u=new URL(value),host=u.hostname.toLowerCase();
  if(u.protocol!=='https:'||u.username||u.password||u.port||u.search||u.hash||isIP(host)||!host.includes('.')||/\.(?:local|localhost|internal|test|invalid|example)$/u.test(host))throw Error('Public URL required');
  if(!allowed.includes(u.href)||registered.some(value=>{try{return new URL(value).href===u.href;}catch{return false;}}))throw Error('Public URL not approved');
  return u;
}
export function publicIPv4(value){
  if(isIP(value)!==4)return false;
  const [a,b,c]=value.split('.').map(Number);
  return !(a===0||a===10||a===127||a>=224||
    (a===100&&b>=64&&b<=127)||(a===169&&b===254)||
    (a===172&&b>=16&&b<=31)||(a===192&&(b===0||b===168||(b===88&&c===99)))||
    (a===198&&(b===18||b===19||(b===51&&c===100)))||(a===203&&b===0&&c===113));
}
export async function resolvePublic(host,{lookup=dnsLookup}={}){
  const rows=await lookup(host,{all:true,family:4});
  if(!Array.isArray(rows)||!rows.length||rows.some(row=>row.family!==4||!publicIPv4(row.address)))throw Error('Public host could not be verified');
  return rows[0].address;
}
export async function anonymousFetch(u,{lookup=dnsLookup,request=httpsRequest,timeout=5000}={}){
  const address=await resolvePublic(u.hostname,{lookup});
  return new Promise((resolve,reject)=>{
    let timer;
    const stop=error=>{clearTimeout(timer);reject(error);};
    const req=request(u,{method:'GET',headers:{Accept:'text/html,text/plain','Accept-Encoding':'identity'},
      lookup:(_host,options,cb)=>options.all?cb(null,[{address,family:4}]):cb(null,address,4)},res=>{
      const mime=(res.headers['content-type']||'').split(';')[0].trim().toLowerCase();
      const encoding=res.headers['content-encoding'];
      if(res.statusCode!==200||!['text/plain','text/html'].includes(mime)||(encoding&&encoding!=='identity')){
        res.destroy();req.destroy();stop(Error('Public response unavailable'));return;
      }
      let size=0;const chunks=[];
      res.on('data',chunk=>{size+=chunk.length;if(size>MAX_BYTES){res.destroy();req.destroy();stop(Error('Public response limit'));}else chunks.push(chunk);});
      res.on('error',()=>stop(Error('Public response failed')));
      res.on('end',()=>{try{const text=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks));clearTimeout(timer);resolve({mime,text});}catch{stop(Error('Unsupported text encoding'));}});
    });
    req.on('error',()=>stop(Error('Public request failed')));
    timer=setTimeout(()=>{req.destroy();stop(Error('Public request timed out'));},timeout);timer.unref();
    req.end();
  });
}
// This function is serialized as a fixed CDP expression into a disposable,
// network-blocked anonymous tab. It never inserts remote HTML into a live DOM.
export function extractAnonymousHTML(html){
  const doc=new DOMParser().parseFromString(html,'text/html');
  if(doc.querySelector('input[type="password"]')||/^(?:sign in|log in|login|ログイン)(?:\s|$)/iu.test(doc.title.trim()))return null;
  for(const node of doc.querySelectorAll('script,style,link,meta,base,object,embed,iframe,frame,form,input,textarea,select,button,svg,video,audio,template,noscript,[hidden],[aria-hidden="true"],[style],.hidden,.sr-only,.visually-hidden,.d-none'))node.remove();
  const root=doc.querySelector('article')||doc.querySelector('main')||doc.body;
  for(const block of root.querySelectorAll('p,br,li,h1,h2,h3,h4,section,div'))block.append(doc.createTextNode('\n'));
  return root.textContent.replace(/[\s\u00a0]+/gu,' ').trim().slice(0,8000);
}
export async function readAnonymousText({url,allowed,registered,call,fetch=anonymousFetch}){
  const u=publicURL(url,allowed,registered);
  const {mime,text}=await fetch(u);
  if(mime==='text/plain')return text.trim().slice(0,8000);
  // Any document subresources must be blocked. The anonymous HTML is parsed
  // in a fresh browser context, separate from the user's authenticated tab.
  const {browserContextId}=await call('Target.createBrowserContext');
  try{
    const {targetId}=await call('Target.createTarget',{url:'about:blank',browserContextId,background:true});
    const {sessionId}=await call('Target.attachToTarget',{targetId,flatten:true});
    await call('Network.enable',{},sessionId);
    await call('Network.setBlockedURLs',{urls:['*']},sessionId);
    const response=await call('Runtime.evaluate',{expression:'('+extractAnonymousHTML.toString()+')('+JSON.stringify(text)+')',returnByValue:true},sessionId);
    if(response.exceptionDetails||typeof response.result?.value!=='string'||!response.result.value.trim())throw Error('Public text unavailable');
    return response.result.value;
  }finally{await call('Target.disposeBrowserContext',{browserContextId});}
}

import {createServer} from 'node:net';
import {openSync,fstatSync,readFileSync,closeSync,constants,lstatSync,unlinkSync,chmodSync} from 'node:fs';
import path from 'node:path';
import {readAnonymousText,publicURL} from './public-text.mjs';
const MAX=32768,version=1;
export function localConfig(home,root=process.env.XDG_CONFIG_HOME||path.join(home,'.config')){
  const file=path.join(root,'faceboard','capabilities.json');
  let fd;
  try{
    fd=openSync(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
    const stat=fstatSync(fd);
    if(!stat.isFile()||stat.uid!==process.getuid()||(stat.mode&0o077)||stat.size>MAX)throw Error('Unsafe configuration');
    const config=JSON.parse(readFileSync(fd,'utf8'));
    if(!config||typeof config!=='object'||config.version!==version)throw Error('Invalid configuration');
    return {version:config.version,...(config.tools?{tools:config.tools}:{}),...(config.publicPages?{publicPages:config.publicPages}:{})};
  }catch{return {};}finally{if(fd!==undefined)closeSync(fd);}
}
const urls=config=>Object.values(config.tools||{}).map(x=>x?.url).filter(x=>typeof x==='string');
// A one-call, root-only public scope. Paths can contain bearer magic links,
 // so arbitrary paths remain eligible only through the existing exact allowlist.
 function oneShotURL(value,registered){
  if(typeof value!=='string'||!/^https:\/\/[a-z0-9.-]{1,253}\/$/u.test(value))throw Error('Public site root required');
  const u=publicURL(value,[value],registered);
  if(registered.some(v=>{try{return new URL(v).origin===u.origin;}catch{return false;}}))throw Error('Registered tool origin');
  return u.href;
 }
const exact=(request,keys)=>request&&typeof request==='object'&&!Array.isArray(request)&&Object.keys(request).length===keys.length&&keys.every(k=>Object.hasOwn(request,k));
export async function handleCapability(request,{config,snapshot,open,call,tabs,publicBrowse,read=readAnonymousText}){
  if(request?.version!==version)throw Error('Unsupported contract');
  if(request.operation==='discover'&&exact(request,['version','operation'])){
    const capabilities=[];
    if(Array.isArray(config.publicPages)&&config.publicPages.length)capabilities.push('read_public');
    if(urls(config).length)capabilities.push('open_registered');
    if(tabs?.())capabilities.push('browser_tabs');
    if(publicBrowse?.())capabilities.push('read_public_site');
    return {version,ok:true,capabilities};
  }
  if(request.operation==='read_public_site'&&exact(request,['version','operation','url'])){
    const conf=publicBrowse?.();
    if(!conf||conf.version!==version)throw Error('Public browse unavailable');
    const registered=urls(conf),url=oneShotURL(request.url,registered);
    // No live-tab access and no persisted approval. Existing reader pins
    // public DNS, rejects redirects, bounds fetch and anonymizes the parse.
    const text=await read({url,allowed:[url],registered,call});
    if(typeof text!=='string'||!text.trim()||text.length>8000)throw Error('Invalid public text');
    return {version,ok:true,public:true,source:'anonymous',text};
  }
  if(request.operation==='list_tabs'&&exact(request,['version','operation'])&&tabs?.())return {version,ok:true,tabs:await tabs().list()};
  if(request.operation==='select_tab'&&exact(request,['version','operation','number'])&&tabs?.()&&Number.isSafeInteger(request.number)&&request.number>0&&request.number<=999999){await tabs().select(request.number);return {version,ok:true,focused:request.number};}
  if(request.operation==='open_registered'&&exact(request,['version','operation','url'])){
    const value=request.url;
    if(typeof value!=='string'||value.length>2048||/[\s\\\x00-\x1f\x7f]/u.test(value)||!urls(config).includes(value))throw Error('Registered URL required');
    const u=new URL(value);
    if(u.protocol!=='https:'||u.username||u.password)throw Error('Registered HTTPS URL required');
    await open(u.href);
    return {version,ok:true,opened:true};
  }
  if(request.operation==='read_public'&&exact(request,['version','operation'])){
    const before=await snapshot();
    if(!before||before.plain!==true)throw Error('No public page');
    const text=await read({url:before.url,allowed:config.publicPages,registered:urls(config),call});
    const after=await snapshot();
    if(!after||after.plain!==true||after.id!==before.id||after.url!==before.url||after.generation!==before.generation||typeof text!=='string'||!text.trim()||text.length>8000)throw Error('Public page changed');
    return {version,ok:true,public:true,source:'anonymous',text};
  }
  throw Error('Operation not supported');
}
export function startCapabilityServer(runtime,{config,snapshot,open,call,tabs,publicBrowse,read}){
  const socket=path.join(runtime,'faceboard-capabilities.sock');
  const owner=lstatSync(runtime);
  if(!owner.isDirectory()||owner.uid!==process.getuid()||(owner.mode&0o077))throw Error('Unsafe runtime');
  try{const existing=lstatSync(socket);if(!existing.isSocket()||existing.uid!==process.getuid())throw Error('Unsafe socket');unlinkSync(socket);}catch(error){if(error.code!=='ENOENT')throw error;}
  const server=createServer({allowHalfOpen:true},conn=>{
    let input=Buffer.alloc(0);
    conn.setTimeout(8000,()=>conn.destroy());
    conn.on('error',()=>{});
    conn.on('data',chunk=>{if(input.length+chunk.length>MAX){conn.destroy();return;}input=Buffer.concat([input,chunk]);});
    conn.on('end',async()=>{
      if(conn.destroyed)return;
      try{
        if(input.at(-1)!==10)throw Error('Invalid frame');
        const request=JSON.parse(input.toString('utf8'));
        const result=await handleCapability(request,{config:config(),snapshot,open,call,tabs,publicBrowse,read});
        if(!conn.destroyed)conn.end(JSON.stringify(result)+'\n');
      }catch{if(!conn.destroyed)conn.end(JSON.stringify({version,ok:false})+'\n');}
    });
  });
  server.listen(socket,()=>chmodSync(socket,0o600));
  return server;
}

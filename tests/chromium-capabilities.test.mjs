import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter,once} from 'node:events';
import {createConnection} from 'node:net';
import {mkdtemp,writeFile,chmod,mkdir,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {publicURL,publicIPv4,resolvePublic,anonymousFetch,readAnonymousText} from '../devices/surface-go2/pending/chromium-controller/public-text.mjs';
import {localConfig,handleCapability,startCapabilityServer} from '../devices/surface-go2/pending/chromium-controller/capability-server.mjs';
const url='https://example.com/',allowed=[url],magic='https://example.com/tool?token=FIXTURE';
const config={version:1,publicPages:allowed,tools:{Calendar:{url:magic}}};
test('exact public allowlist and pinned IPv4 deny private network and token links',async()=>{
  assert.equal(publicURL(url,allowed).href,url);
  for(const bad of ['http://example.com/','https://example.com/?token=x','https://example.com/#x','https://user:pass@example.com/','https://127.0.0.1/','https://host.local/','https://example.com:8443/','https://example.com/other'])assert.throws(()=>publicURL(bad,[bad===url?'':url,bad].filter(x=>x!=='https://example.com/other')));
  assert.throws(()=>publicURL(url,allowed,[url]));
  for(const bad of ['127.0.0.1','10.0.0.1','169.254.1.1','192.168.1.1','172.16.1.1','100.64.0.1','198.18.0.1','192.0.2.1','198.51.100.1','203.0.113.1','::1','224.0.0.1'])assert.equal(publicIPv4(bad),false);
  assert.equal(publicIPv4('93.184.216.1'),true);
  assert.equal(await resolvePublic('example.com',{lookup:async()=>[{address:'93.184.216.1',family:4}]}),'93.184.216.1');
  await assert.rejects(resolvePublic('example.com',{lookup:async()=>[{address:'93.184.216.1',family:4},{address:'127.0.0.1',family:4}]}));
});
function transport({status=200,mime='text/plain',text='public',encoding,addresses=['93.184.216.1']}={}){
  const requests=[];
  return {requests,lookup:async()=>addresses.map(address=>({address,family:4})),request:(u,options,handle)=>{
    const req=new EventEmitter();req.destroy=()=>{};req.end=()=>{
      options.lookup(u.hostname,{all:false},(err,address,family)=>requests.push({address,family,headers:options.headers,method:options.method}));
      const response=new EventEmitter();response.statusCode=status;response.headers={'content-type':mime,...(encoding?{'content-encoding':encoding}:{})};response.destroy=()=>{};
      handle(response);response.emit('data',Buffer.from(text));response.emit('end');
    };return req;
  }};
}
test('anonymous fetch uses a pinned address, GET, no credentials or redirects',async()=>{
  const f=transport();
  assert.deepEqual(await anonymousFetch(new URL(url),f),{mime:'text/plain',text:'public'});
  assert.equal(f.requests[0].address,'93.184.216.1');
  assert.equal(f.requests[0].method,'GET');
  assert.deepEqual(Object.keys(f.requests[0].headers).sort(),['Accept','Accept-Encoding']);
  for(const options of [{status:302},{mime:'application/pdf'},{encoding:'gzip'},{text:'x'.repeat(262145)},{addresses:['127.0.0.1']}])await assert.rejects(anonymousFetch(new URL(url),transport(options)));
});
test('anonymous HTML parse uses a disposable context and blocks network; text path no CDP',async()=>{
  const commands=[];
  const call=async(method,params,session)=>{commands.push({method,params,session});return method==='Target.createBrowserContext'?{browserContextId:'anon'}:method==='Target.createTarget'?{targetId:'page'}:method==='Target.attachToTarget'?{sessionId:'session'}:method==='Runtime.evaluate'?{result:{value:'Public text'}}:{};};
  const args={url,allowed,registered:[],call,fetch:async()=>({mime:'text/html',text:'<h1>fixture</h1>'})};
  assert.equal(await readAnonymousText(args),'Public text');
  assert.deepEqual(commands.map(c=>c.method),['Target.createBrowserContext','Target.createTarget','Target.attachToTarget','Network.enable','Network.setBlockedURLs','Runtime.evaluate','Target.disposeBrowserContext']);
  assert.deepEqual(commands[4].params,{urls:['*']});
  assert.equal(await readAnonymousText({...args,fetch:async()=>({mime:'text/plain',text:'Plain text'})}),'Plain text');
});
test('fixed capability commands require exact registered URL or unchanged public snapshot',async()=>{
  let calls=[],snapshot={id:'external',generation:1,url,plain:true};
  const context={config,snapshot:async()=>snapshot,open:async value=>calls.push(value),read:async()=> 'fixture'};
  const capability=await handleCapability({version:1,operation:'discover'},context);
  assert.deepEqual(capability.capabilities,['read_public','open_registered']);
  assert.deepEqual(await handleCapability({version:1,operation:'open_registered',url:magic},context),{version:1,ok:true,opened:true});
  assert.deepEqual(calls,[magic]);
  const result=await handleCapability({version:1,operation:'read_public'},context);
  assert.deepEqual(result,{version:1,ok:true,public:true,source:'anonymous',text:'fixture'});
  for(const req of [{version:2,operation:'discover'},{version:1,operation:'read_public',url},{version:1,operation:'open_registered',url:'https://example.com/other'}])await assert.rejects(handleCapability(req,context));
  snapshot={...snapshot,plain:false};await assert.rejects(handleCapability({version:1,operation:'read_public'},context));
  snapshot={...snapshot,plain:true};await assert.rejects(handleCapability({version:1,operation:'read_public'},{...context,read:async()=>{snapshot={...snapshot,generation:2};return 'fixture';}}));
});
test('private config mode and actual dedicated socket response never echo URL',async t=>{
  const home=await mkdtemp(join(tmpdir(),'faceboard-cap-sock-'));
  t.after(()=>rm(home,{recursive:true,force:true}));
  const folder=join(home,'faceboard');await mkdir(folder);
  const file=join(folder,'capabilities.json');await writeFile(file,JSON.stringify(config),{mode:0o600});
  assert.deepEqual(localConfig(home,home),config);
  await chmod(file,0o644);assert.deepEqual(localConfig(home,home),{});
  await chmod(file,0o600);
  const opened=[];
  const server=startCapabilityServer(home,{config:()=>localConfig(home,home),snapshot:async()=>({id:'a',generation:1,url,plain:true}),open:async u=>opened.push(u),read:async()=> 'fixture'});
  await once(server,'listening');t.after(()=>server.close());
  async function request(value){const c=createConnection(join(home,'faceboard-capabilities.sock'));await once(c,'connect');let body='';c.on('data',d=>body+=d);c.end(JSON.stringify(value)+'\n');await once(c,'end');return JSON.parse(body);}
  assert.deepEqual(await request({version:1,operation:'open_registered',url:magic}),{version:1,ok:true,opened:true});
  assert.deepEqual(opened,[magic]);
  assert.deepEqual(await request({version:1,operation:'read_public'}),{version:1,ok:true,public:true,source:'anonymous',text:'fixture'});
  assert.deepEqual(await request({version:1,operation:'arbitrary'}),{version:1,ok:false});
  const helper=new URL('../common/capabilities/faceboard-capability',import.meta.url);
  const env={...process.env,XDG_CONFIG_HOME:home,XDG_RUNTIME_DIR:home};
  const run=async(...args)=>JSON.parse((await promisify(execFile)(helper.pathname,args,{env,timeout:10000})).stdout);
  assert.deepEqual(await run('discover'),{ok:true,readPublic:true,openRegistered:true,readDrive:false});
  assert.deepEqual(await run('open-registered','Calendar'),{ok:true,opened:true});
  assert.deepEqual(await run('read-public'),{ok:true,text:'fixture'});
});

test('new capability helper socket uses fixed number and one explicit public root',async t=>{
 const home=await mkdtemp(join(tmpdir(),'faceboard-browse-sock-'));t.after(()=>rm(home,{recursive:true,force:true}));
 let selected;
 const server=startCapabilityServer(home,{config:()=>({}),tabs:()=>({list:async()=>[{number:3,host:'example.org'}],select:async n=>{selected=n;}}),publicBrowse:()=>({version:1}),read:async args=>{assert.equal(args.url,'https://example.org/');return 'public fixture';}});
 await once(server,'listening');t.after(()=>server.close());
 const helper=new URL('../common/capabilities/faceboard-capability',import.meta.url);
 const env={...process.env,XDG_RUNTIME_DIR:home,XDG_CONFIG_HOME:home};
 const run=async(...args)=>JSON.parse((await promisify(execFile)(helper.pathname,args,{env,timeout:10000})).stdout);
 const caps=await run('discover');assert.equal(caps.browserTabs,true);assert.equal(caps.readPublicSite,true);
 assert.deepEqual(await run('list-tabs'),{ok:true,tabs:[{number:3,host:'example.org'}]});
 assert.deepEqual(await run('select-tab','3'),{ok:true,focused:3});assert.equal(selected,3);
 assert.deepEqual(await run('read-public-site','https://example.org/'),{ok:true,text:'public fixture'});
 await assert.rejects(run('read-public-site','https://example.org/?token=FIXTURE'));
});

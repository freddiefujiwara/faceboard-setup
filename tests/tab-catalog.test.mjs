import test from 'node:test';
import assert from 'node:assert/strict';
import {tabCatalog,publicTabOrigin} from '../devices/surface-go2/pending/chromium-controller/tab-catalog.mjs';
import {handleCapability} from '../devices/surface-go2/pending/chromium-controller/capability-server.mjs';
test('numbered tabs track only explicit public exact targets, never titles, URLs or IDs',async()=>{
 let pages=[],activated=[];
 const registered=()=>['https://private.example.org/login?token=SECRET'];
 const t=tabCatalog({pages:async()=>pages,activate:async id=>activated.push(id),registered,verify:async()=> '93.184.216.1'});
 pages=[{targetId:'id1',url:'https://example.org/path',title:'PRIVATE'},{targetId:'id2',url:'https://example.org/path2'},{targetId:'manual',url:'https://another.org/'},{targetId:'private',url:'https://private.example.org/'},{targetId:'query',url:'https://example.org/?token=SECRET'}];
 for(const p of pages.filter(p=>p.targetId!=='manual'))await t.remember(p.targetId,p.url);
 assert.deepEqual(await t.list(),[{number:1,host:'example.org'},{number:2,host:'example.org'}]);
 await t.select(2);assert.deepEqual(activated,['id2']);
 pages[1].url='https://another.org/';await assert.rejects(t.select(2));assert.deepEqual(await t.list(),[{number:1,host:'example.org'}]);
 t.changed('id1','https://private.example.org/');assert.deepEqual(await t.list(),[]);
 await t.remember('id3','https://example.org/');pages.push({targetId:'id3',url:'https://example.org/'});assert.deepEqual(await t.list(),[{number:3,host:'example.org'}]);
 for(const bad of ['http://example.org/','https://127.0.0.1/','https://host.local/','https://user:pwd@example.org/','https://example.org/#secret','https://private.example.org/'])assert.equal(publicTabOrigin(bad,registered()),null);
});
test('new capability only when controller provides catalog and exact request shape',async()=>{
 let selected;
 const ctx={config:{},tabs:()=>({list:async()=>[{number:44,host:'example.org'}],select:async number=>{selected=number;}})};
 assert.deepEqual((await handleCapability({version:1,operation:'discover'},ctx)).capabilities,['browser_tabs']);
 assert.deepEqual(await handleCapability({version:1,operation:'list_tabs'},ctx),{version:1,ok:true,tabs:[{number:44,host:'example.org'}]});
 assert.deepEqual(await handleCapability({version:1,operation:'select_tab',number:44},ctx),{version:1,ok:true,focused:44});
 assert.equal(selected,44);
 for(const bad of [{version:1,operation:'list_tabs',url:'secret'}, {version:1,operation:'select_tab',number:'44'},{version:1,operation:'select_tab',number:0},{version:1,operation:'select_tab',number:44,url:'secret'}])await assert.rejects(handleCapability(bad,ctx));
 await assert.rejects(handleCapability({version:1,operation:'list_tabs'},{config:{}}));
});
test('one-shot exact public site scope is anonymous, root-only, not registered, not persisted',async()=>{
 const reads=[];
 const ctx={config:{publicPages:['https://existing.org/']},publicBrowse:()=>({version:1,tools:{Secret:{url:'https://private.org/login?token=FIXTURE'}}}),read:async args=>{reads.push(args);return 'public text';}};
 assert.deepEqual((await handleCapability({version:1,operation:'discover'},ctx)).capabilities,['read_public','read_public_site']);
 assert.deepEqual(await handleCapability({version:1,operation:'read_public_site',url:'https://example.org/'},ctx),{version:1,ok:true,public:true,source:'anonymous',text:'public text'});
 assert.deepEqual(reads[0].allowed,['https://example.org/']);
 assert.equal(reads[0].url,'https://example.org/');
 assert.deepEqual(ctx.config.publicPages,['https://existing.org/']);
 for(const url of ['https://private.org/','https://example.org/?token=SECRET','https://example.org/path','https://example.org/#token','http://example.org/','https://127.0.0.1/','https://host.local/','https://user:pass@example.org/','https://example.org:8443/'])await assert.rejects(handleCapability({version:1,operation:'read_public_site',url},ctx));
 assert.equal(reads.length,1);
 await assert.rejects(handleCapability({version:1,operation:'read_public_site',url:'https://example.org/'},{config:{}}));
});

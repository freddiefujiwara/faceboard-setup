import test from 'node:test';
import assert from 'node:assert/strict';
import {chooseHome,openManualTarget} from '../devices/surface-go2/pending/chromium-controller/manual-targets.mjs';
const home='http://127.0.0.1:2525/';
test('duplicate existing exact Faceboard homes can focus deterministically; private pages excluded',()=>{
 const pages=[{targetId:'z',type:'page',url:home},{targetId:'a',type:'page',url:home},{targetId:'private',type:'page',url:home+'secret'},{targetId:'other',type:'page',url:'https://example.org/'}];
 assert.equal(chooseHome(pages,null,home),'a');
 assert.equal(chooseHome(pages,'z',home),'z');
 assert.equal(chooseHome(pages.filter(p=>p.targetId!=='z'),'z',home),'a');
 assert.equal(chooseHome(pages.slice(2),null,home),null);
});
test('new exact target created by CDP even if another same URL already exists',async()=>{
 const calls=[],codes=[],url='https://example.org/';let reads=0;
 const call=async(method,args)=>{calls.push([method,args]);return method==='Target.createTarget'?{targetId:'new'}:method==='Target.attachToTarget'?{sessionId:'session'}:method==='Page.navigate'?{loaderId:'fresh'}:{};};
 const pages=async()=>[{targetId:'existing-private',type:'page',url},{targetId:'new',type:'page',url:reads++===0?'about:blank':url}];
 assert.equal(await openManualTarget(url,{call,pages,diagnose:c=>codes.push(c),sleep:async()=>{}}),'new');
 assert.deepEqual(calls.map(x=>x[0]),['Target.createTarget','Target.attachToTarget','Page.navigate','Target.detachFromTarget','Target.activateTarget']);
 assert.deepEqual(codes,['TARGET_CONFIRMED']);
 assert.ok(calls.every(x=>x[1].targetId!=='existing-private'));
 const redirect=async()=>[{targetId:'new',type:'page',url:'https://other.org/'}];
 assert.equal(await openManualTarget(url,{call,pages:redirect,diagnose:c=>codes.push(c),sleep:async()=>{}}),null);
 assert.ok(codes.includes('TARGET_URL_CHANGED'));
 assert.doesNotMatch(JSON.stringify(codes),/example|other|private|new/);
});

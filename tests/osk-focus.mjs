import test from 'node:test';
import assert from 'node:assert/strict';
import {focusedEditable, focusExpression, startFocusPolling} from '../devices/surface-go2/pending/japanese-osk/focus.mjs';

const doc = (node, focused = true) => ({activeElement: node, hasFocus: () => focused});
const input = (type, extra = {}) => ({tagName:'INPUT', type, get value() { throw Error('Do not read'); }, ...extra});
test('text, password, textarea and contenteditable focus', () => {
  for (const type of ['text','password','search','email','url','tel','number'])
    assert.equal(focusedEditable(doc(input(type))), true);
  assert.equal(focusedEditable(doc({tagName:'TEXTAREA'})), true);
  assert.equal(focusedEditable(doc({tagName:'DIV', isContentEditable:true})), true);
});
test('disabled, readonly, non-text input, blur', () => {
  for (const type of ['button','checkbox','file','radio','hidden','submit'])
    assert.equal(focusedEditable(doc(input(type))), false);
  assert.equal(focusedEditable(doc(input('text',{disabled:true}))), false);
  assert.equal(focusedEditable(doc(input('password',{readOnly:true}))), false);
  assert.equal(focusedEditable(doc({tagName:'DIV'})), false);
  assert.equal(focusedEditable(doc(input('text'), false)), false);
  assert.equal(focusedEditable(doc(input('text',{getAttribute: x => x === 'aria-readonly' ? 'true' : null}))), false);
});
test('shadow and iframe focus fallback', () => {
  assert.equal(focusedEditable(doc({shadowRoot:{activeElement:input('text')}})), true);
  assert.equal(focusedEditable(doc({tagName:'IFRAME',contentDocument:doc(input('password'))})), true);
  assert.equal(focusedEditable(doc({tagName:'IFRAME',contentDocument:doc({tagName:'BODY'})})), false);
  assert.equal(focusedEditable(doc({tagName:'IFRAME',contentDocument:null})), true);
  assert.equal(focusedEditable(doc({tagName:'IFRAME',get contentDocument(){throw Error('cross-origin');}})), true);
  assert.equal(Function('document','return '+focusExpression)(doc(input('password'))), true);
});
const pause = ms => new Promise(r => setTimeout(r,ms));
async function waitFor(fn) {
  for(let i=0;i<100;i++) { if(fn()) return; await pause(3); }
  assert.fail('Timed out');
}
test('disabled mode performs no work', async () => {
  let calls=0;
  const p=startFocusPolling({activeTarget:()=>{calls++;},evaluate:()=>{calls++;},signal:()=>{calls++;},interval:2});
  await pause(10); await p.stop(); assert.equal(calls,0);
});
test('debounce, single-flight, open/close, stop without a polling leak', async () => {
  let focused=true, concurrent=0, max=0, calls=0;
  const signals=[];
  const p=startFocusPolling({enabled:true,activeTarget:()=> 'home',
    evaluate:async () => { calls++; concurrent++; max=Math.max(max,concurrent); await pause(5); concurrent--; return focused; },
    signal:async s => {signals.push(s);},interval:2,hideDelay:10});
  try {
    await waitFor(()=>signals.length===1); assert.deepEqual(signals,['SIGUSR2']);
    focused=false; await waitFor(()=>signals.length===2);
    assert.deepEqual(signals,['SIGUSR2','SIGUSR1']); assert.equal(max,1);
  } finally { await p.stop(); }
  const before=calls; await pause(15); assert.equal(calls,before);
});
test('stop hides the displayed keyboard and is idempotent', async () => {
  const signals=[];
  const p=startFocusPolling({enabled:true,activeTarget:()=> 'external',evaluate:async()=>true,signal:async s=>signals.push(s),interval:2});
  await waitFor(()=>signals.length===1); await p.stop(); await p.stop();
  assert.deepEqual(signals,['SIGUSR2','SIGUSR1']);
});
test('stale hidden target result cannot open keyboard', async () => {
  let target='home', release, started=false;
  const signals=[];
  const p=startFocusPolling({enabled:true,activeTarget:()=>target,
    evaluate:async id => { if(id==='home') {started=true; return new Promise(r=>release=r);} return false; },
    signal:async s=>signals.push(s),interval:2});
  try { await waitFor(()=>started); target='external'; release(true); await pause(20); assert.deepEqual(signals,[]); }
  finally { await p.stop(); }
});
test('disconnect hides keyboard without leaking a poll', async () => {
  let connected=true;
  const signals=[];
  const p=startFocusPolling({enabled:true,activeTarget:()=> 'home',evaluate:async()=>{if(!connected)throw Error('offline'); return true;},
    signal:async s=>signals.push(s),interval:2});
  try { await waitFor(()=>signals.length===1); connected=false; await waitFor(()=>signals.length===2); assert.deepEqual(signals,['SIGUSR2','SIGUSR1']); }
  finally { await p.stop(); }
});

test('short blur then focus cancels pending hide; sustained blur hides once', async () => {
  let focused=true, ms=0, samples=0;
  const signals=[];
  const p=startFocusPolling({enabled:true,activeTarget:()=> 'home',
    evaluate:async()=>{samples++;return focused;},signal:async s=>signals.push(s),
    interval:2,hideDelay:1000,now:()=>ms});
  async function sample(){const before=samples; await waitFor(()=>samples>before); await pause(1);}
  try {
    await waitFor(()=>signals.length===1);
    focused=false; ms=100; await sample(); ms=900; await sample();
    assert.deepEqual(signals,['SIGUSR2']);
    focused=true; await sample(); ms=1200; await sample();
    assert.deepEqual(signals,['SIGUSR2']);
    focused=false; await sample(); ms=2199; await sample(); assert.equal(signals.length,1);
    ms=2200; await waitFor(()=>signals.length===2); assert.deepEqual(signals,['SIGUSR2','SIGUSR1']);
  } finally {await p.stop();}
});

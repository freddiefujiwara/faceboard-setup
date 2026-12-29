import test from 'node:test';
import assert from 'node:assert/strict';
import {FocusPolicy, createWakeAction, wakeAccepted} from '../devices/surface-go2/pending/tab-focus/focus-policy.mjs';
const idle={buttons:[{id:'microphone',icon:'microphone',enabled:true}]};
const active={buttons:[{id:'microphone',label:'×',enabled:true}]};
test('home priority invalidates slow external completion without closing it', () => {
  const p=new FocusPolicy();
  const g=p.beginExternal('fixture'); p.focusHome();
  assert.equal(p.externalReady('fixture',g),false);
  assert.equal(p.foreground,'home'); assert.equal(p.external,'fixture');
  assert.equal(p.focusExternal(),true); assert.equal(p.foreground,'external');
  p.focusHome(); assert.equal(p.external,'fixture');
});
test('normal URL navigation maintains one external, home URL closes it', () => {
  const p=new FocusPolicy(); const a=p.beginExternal('a'), b=p.beginExternal('b');
  assert.equal(p.externalReady('a',a),false);
  assert.equal(p.externalReady('b',b),true); assert.equal(p.external,'b');
  p.openHome(); assert.equal(p.external,null); assert.equal(p.focusExternal(),false);
});
test('accepted 200 only, active/missing/disabled/duplicate microphone guard', () => {
  assert.equal(wakeAccepted(idle,200),true);
  for(const code of [201,202,400,409,500]) assert.equal(wakeAccepted(idle,code),false);
  for(const overlay of [active,null,{buttons:[]},{buttons:[{...idle.buttons[0],enabled:false}]},{buttons:[idle.buttons[0],idle.buttons[0]]}])
    assert.equal(wakeAccepted(overlay,200),false);
});
test('no repeated wake during pending post; rejected request never focuses', async () => {
  let resolve, posts=0, focuses=0;
  const wake=createWakeAction(()=>{focuses++;});
  const first=wake(idle,()=>{posts++;return new Promise(r=>resolve=r);});
  assert.equal(await wake(idle,()=>{posts++;return 200;}),false);
  resolve(200); assert.equal(await first,true);
  assert.equal(await wake(active,()=>{posts++;return 200;}),false);
  assert.equal(await wake(idle,()=>{posts++;return 409;}),false);
  assert.equal(posts,2); assert.equal(focuses,1);
});

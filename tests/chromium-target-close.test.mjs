import test from 'node:test';
import assert from 'node:assert/strict';
import {closeTarget} from '../devices/surface-go2/pending/chromium-controller/target-close.mjs';
const existing=[{targetId:'external'},{targetId:'home'}],gone=[{targetId:'home'}];
test('missing target is already closed, no CDP call',async()=>{
  await closeTarget('external',{pages:async()=>gone,call:async()=>assert.fail('unexpected CDP call')});
});
test('target disappears between list and close; still-existing error propagates',async()=>{
  const error=new Error('No target found for targetId');let count=0;
  await closeTarget('external',{pages:async()=>++count===1?existing:gone,call:async()=>{throw error;}});
  await assert.rejects(closeTarget('external',{pages:async()=>existing,call:async()=>{throw error;}}),error);
});
test('successful close waits for independently observed disappearance; bounded timeout',async()=>{
  let requests=[],polls=0,waits=0;
  await closeTarget('external',{pages:async()=>++polls<4?existing:gone,call:async(...args)=>requests.push(args),wait:async(ms)=>{assert.equal(ms,25);waits++;}});
  assert.deepEqual(requests,[['Target.closeTarget',{targetId:'external'}]]);
  assert.equal(waits,2);
  await assert.rejects(closeTarget('external',{pages:async()=>existing,call:async()=>{},wait:async()=>{},pollLimit:3}),/did not close/);
  let count=0;
  await closeTarget('external',{pages:async()=>++count<3?existing:gone,call:async()=>{}}); // default real wait
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {HOME_URL, HOME_CSS, browserArgs, homeReady, homeCss, readinessLog} from '../devices/surface-go2/pending/kiosk-tuning.mjs';
test('direct home URL and both history navigation switches', () => {
  assert.deepEqual(browserArgs(), ['--overscroll-history-navigation=0',
  '--disable-features=OverscrollHistoryNavigation,TouchpadOverscrollHistoryNavigation', HOME_URL]);
});
test('only skip navigation for a ready home document', () => {
  assert.equal(homeReady({url:HOME_URL,readyState:'complete'}),true);
  assert.equal(homeReady({url:HOME_URL,readyState:'interactive'}),true);
  assert.equal(homeReady({url:HOME_URL,readyState:'loading'}),false);
  assert.equal(homeReady({url:'about:blank',readyState:'complete'}),false);
  assert.equal(homeReady(null),false);
});
test('CSS is home only; timings are monotonic', () => {
  assert.equal(homeCss({url:HOME_URL}),HOME_CSS);
  assert.equal(homeCss({url:'https://example.com'}),'');
  assert.match(HOME_CSS,/cursor: none !important/);
  assert.match(HOME_CSS,/overscroll-behavior-x: none/);
  assert.equal(readinessLog('BROWSER_READY_MS',100,205.2),'BROWSER_READY_MS=105');
  assert.equal(readinessLog('HOME_READY_MS',100,300),'HOME_READY_MS=200');
  assert.throws(()=>readinessLog('HOME_READY_MS',10,9));
  assert.throws(()=>readinessLog('unknown',0,1));
});

test('mode file keeps default kiosk and cleanly toggles full-screen flags',async()=>{
  const {kioskMode,applyKioskMode}=await import('../devices/surface-go2/pending/kiosk-tuning.mjs');
  assert.equal(kioskMode(null),true);
  assert.equal(kioskMode('{"kiosk":false}'),false);
  assert.equal(kioskMode('{"kiosk":true}'),true);
  assert.throws(()=>kioskMode('null'));
  assert.throws(()=>kioskMode('{"kiosk":"yes"}'));
  assert.throws(()=>applyKioskMode([],null));
  assert.deepEqual(applyKioskMode(['--kiosk','--start-fullscreen','--profile-directory=Default',HOME_URL],false),['--profile-directory=Default',HOME_URL]);
  assert.deepEqual(applyKioskMode(['--kiosk',HOME_URL],true),['--kiosk',HOME_URL]);
  assert.equal(homeCss({url:HOME_URL},false),'');
  assert.equal(homeCss({url:HOME_URL},true),HOME_CSS);
});

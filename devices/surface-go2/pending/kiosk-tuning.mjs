// Pure helpers for the future Chromium controller, not a full controller.
export const HOME_URL = 'http://127.0.0.1:2525/';
export const HOME_CSS = 'html, body, * { cursor: none !important; } html, body { overscroll-behavior-x: none; }';
export function browserArgs() {
  return ['--overscroll-history-navigation=0',
    '--disable-features=OverscrollHistoryNavigation,TouchpadOverscrollHistoryNavigation', HOME_URL];
}
export function homeReady(document) {
  return document?.url === HOME_URL && ['interactive', 'complete'].includes(document.readyState);
}
export function homeCss(document,enabled=true) {
  return enabled&&document?.url === HOME_URL ? HOME_CSS : '';
}
// Times use monotonic milliseconds from one controller boot.
export function readinessLog(label, start, end) {
  if (!['BROWSER_READY_MS', 'HOME_READY_MS'].includes(label) ||
      !Number.isFinite(start) || !Number.isFinite(end) || end < start) throw new Error('Invalid readiness time');
  return label + '=' + Math.round(end - start);
}

// Read the display mode from the same per-user configuration as settings.
// Absence keeps the kiosk default. Refuse malformed configuration.
export function kioskMode(text) {
  if(text===null)return true;
  const data=JSON.parse(text);
  if(!data||typeof data.kiosk!=='boolean')throw Error('Invalid kiosk mode');
  return data.kiosk;
}
export function applyKioskMode(args,enabled) {
  if(typeof enabled!=='boolean')throw Error('Invalid kiosk mode');
  const filtered=args.filter(argument=>argument!=='--kiosk'&&argument!=='--start-fullscreen');
  return enabled?['--kiosk',...filtered]:filtered;
}

// Pure integration model; the real Chromium controller is not included here.
export class FocusPolicy {
  generation = 0;
  external = null;
  foreground = 'home';
  beginExternal(id) {
    this.external = id;
    return ++this.generation;
  }
  externalReady(id, generation) {
    if (this.external !== id || this.generation !== generation) return false;
    this.foreground = 'external';
    return true;
  }
  focusHome() {
    ++this.generation;
    this.foreground = 'home';
  }
  focusExternal() {
    if (this.external === null) return false;
    this.foreground = 'external';
    return true;
  }
  openHome() {
    this.focusHome();
    this.external = null;
  }
}
export function wakeAccepted(overlay, status) {
  if (status !== 200 || !Array.isArray(overlay?.buttons)) return false;
  const buttons = overlay.buttons.filter(b=>b?.id==='microphone');
  return buttons.length===1 && buttons[0].icon==='microphone' && buttons[0].enabled===true;
}
export function createWakeAction(focusHome) {
  let pending = false;
  return async (overlay, post) => {
    if (pending || !wakeAccepted(overlay, 200)) return false;
    pending = true;
    try {
      const status = await post();
      if (!wakeAccepted(overlay, status)) return false;
      await focusHome();
      return true;
    } catch { return false; }
    finally { pending = false; }
  };
}

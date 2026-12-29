// Self-contained expression for Chromium Runtime.evaluate. Never reads value,
// text, selection, labels, URLs or passwords.
export function focusedEditable(doc = document) {
  if (!doc?.hasFocus?.()) return false;
  let node = doc.activeElement;
  const seen = new Set();
  while (node && !seen.has(node)) {
    seen.add(node);
    if (node.shadowRoot?.activeElement) {
      node = node.shadowRoot.activeElement;
      continue;
    }
    const tag = node.tagName?.toLowerCase();
    if (tag === 'iframe' || tag === 'frame') {
      // A focused cross-origin frame cannot be inspected from this context.
      // Allow the keyboard so the user can still type into that frame.
      try {
        const frame = node.contentDocument;
        if (!frame) return true;
        node = frame.activeElement;
        continue;
      } catch { return true; }
    }
    if (node.disabled || node.readOnly || node.getAttribute?.('aria-disabled') === 'true' ||
        node.getAttribute?.('aria-readonly') === 'true') return false;
    if (tag === 'textarea') return true;
    if (tag === 'input') {
      return ['text','password','search','email','url','tel','number'].includes(node.type || 'text');
    }
    return node.isContentEditable === true;
  }
  return false;
}
export const focusExpression = '(' + focusedEditable.toString() + ')()';

// Opt-in polling. Caller supplies the currently visible target and session.
// Never overlap requests; discard stale target results; only signal changes.
export function startFocusPolling({enabled = false, activeTarget, evaluate, signal, interval = 400, hideDelay = 1000, now = () => performance.now()}) {
  if (!enabled) return {stop: async () => {}};
  let stopped = false, timer, pending = Promise.resolve(), last = false;
  let blurSince = null;
  async function tick() {
    try {
      const target = activeTarget();
      const result = target ? await evaluate(target, focusExpression) : false;
      if (stopped || activeTarget() !== target) return;
      const next = result === true;
      if (next) {
        blurSince = null;
        if (!last) { await signal('SIGUSR2'); last = true; }
      } else if (last) {
        blurSince ??= now();
        if (now() - blurSince >= hideDelay) {
          await signal('SIGUSR1');
          last = false;
          blurSince = null;
        }
      }
    } catch {
      // Retry on the next poll; do not expose document input or error contents.
      blurSince = null;
      if (last && !stopped) {
        try { await signal('SIGUSR1'); last = false; } catch {}
      }
    } finally {
      if (!stopped) timer = setTimeout(() => { pending = tick(); }, interval);
    }
  }
  timer = setTimeout(() => { pending = tick(); }, interval);
  return {stop: async () => {
    stopped = true;
    clearTimeout(timer);
    await pending;
    if (last) { last = false; await signal('SIGUSR1'); }
  }};
}

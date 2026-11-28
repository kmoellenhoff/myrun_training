// WebSocket mit automatischer Wiederverbindung und Wächter (keine Nachricht > 5 s = Verbindung gilt als weg).

export function connectLive({ onSnapshot, onEvent, onStatus }) {
  let ws = null, closed = false, delay = 500, lastMsg = 0, up = false;

  function setUp(v) { if (v !== up) { up = v; onStatus(v); } }

  function open() {
    if (closed) return;
    const url = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws';
    try { ws = new WebSocket(url); } catch (e) { retry(); return; }
    const mine = ws;
    mine.onopen = () => { lastMsg = Date.now(); delay = 500; };
    mine.onmessage = (ev) => {
      lastMsg = Date.now();
      setUp(true);
      let m = null;
      try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.type === 'snapshot') onSnapshot(m.data);
      else if (m.type === 'event') onEvent(m.data);
    };
    mine.onclose = () => { if (ws === mine) { setUp(false); retry(); } };
    mine.onerror = () => { try { mine.close(); } catch (e) { /* egal */ } };
  }

  function retry() {
    if (closed) return;
    setTimeout(open, delay);
    delay = Math.min(3000, Math.round(delay * 1.6));
  }

  setInterval(() => {
    if (!ws) return;
    if (ws.readyState === 1) {
      try { ws.send('{"type":"ping"}'); } catch (e) { /* egal */ }
      if (Date.now() - lastMsg > 5000) { setUp(false); try { ws.close(); } catch (e) { /* egal */ } }
    }
  }, 2000);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && ws && ws.readyState > 1) { delay = 200; }
  });

  open();
  return { close() { closed = true; if (ws) ws.close(); } };
}

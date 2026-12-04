// Rolle (Indoor Cycling / FTMS): Status, Messwerte, Gerätesuche, Merken, Verbinden, Trennen, Vergessen.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear, num } from '../util.js';
import { formatPower, formatCadence, formatGrade } from '../bike-ui-model.js';

const SERVICE_LABELS = {
  '00001826-0000-1000-8000-00805f9b34fb': 'FTMS',
  '00001818-0000-1000-8000-00805f9b34fb': 'Cycling Power',
  '00001816-0000-1000-8000-00805f9b34fb': 'CSC',
  '1826': 'FTMS',
  '1818': 'Cycling Power',
  '1816': 'CSC',
};

function serviceLabel(uuid) {
  const key = String(uuid || '').toLowerCase();
  return SERVICE_LABELS[key] || String(uuid || '');
}

function formatPowerRange(range) {
  const lo = Number.isFinite(range?.minimum) ? String(Math.round(range.minimum)) : '–';
  const hi = Number.isFinite(range?.maximum) ? `${Math.round(range.maximum)} W` : '–';
  const inc = Number.isFinite(range?.increment) && range.increment > 0
    ? ` (Schritt ${Math.round(range.increment)} W)`
    : '';
  return `${lo}–${hi}${inc}`;
}

function formatInclinationRange(range) {
  const lo = formatGrade(range?.minimum);
  const hi = formatGrade(range?.maximum);
  const inc = Number.isFinite(range?.increment) && range.increment > 0
    ? ` (Schritt ${num(range.increment)} %)`
    : '';
  return `${lo} bis ${hi}${inc}`;
}

export function mountTrainerPanel(box, isActive = () => false) {
  let data = null;
  let loadError = null;
  let devices = null;
  let scanning = false;
  let busy = false;
  let destroyed = false;
  let polling = false;
  let reqSeq = 0;

  const row = (k, v) => h('tr', null, h('th', null, k), h('td', { class: 'num' }, v));

  async function refresh(force = false) {
    if (destroyed) return;
    if (!force && polling) return;
    polling = true;
    const seq = ++reqSeq;
    try {
      const next = await api.trainer();
      if (destroyed || seq !== reqSeq) return;
      data = next;
      loadError = null;
    } catch (e) {
      if (destroyed || seq !== reqSeq) return;
      loadError = e.message;
    } finally {
      if (seq === reqSeq) polling = false;
    }
    if (!destroyed) paint();
  }

  async function act(fn, okText, onSuccess = null) {
    if (busy || scanning || destroyed) return;
    busy = true;
    paint();
    try {
      const res = await fn();
      if (destroyed) return;
      if (res && typeof res === 'object') {
        data = res;
        loadError = null;
      }
      if (onSuccess) onSuccess();
      ctx.notify(okText, 'ok');
    } catch (e) {
      if (!destroyed) ctx.notify(e.message, 'error');
    } finally {
      busy = false;
    }
    if (!destroyed) await refresh(true);
  }

  async function scan() {
    if (scanning || busy || destroyed || isActive()) return;
    scanning = true;
    devices = null;
    paint();
    try {
      const found = await api.trainerScan();
      if (destroyed) return;
      devices = Array.isArray(found) ? found : [];
    } catch (e) {
      if (!destroyed) ctx.notify(e.message, 'error');
    } finally {
      scanning = false;
    }
    if (!destroyed) paint();
  }

  function paint() {
    clear(box);
    if (!data) {
      box.append(h('p', { class: loadError ? 'err' : 'muted' }, loadError || 'Lade …'));
      return;
    }

    const t = data;
    const active = Boolean(isActive());
    const bikeActive = Boolean(active && ctx.snap?.sport === 'bike');
    const connected = Boolean(t.connected);
    const known = t.known || null;

    box.append(
      h('p', null,
        'Verbindung Pi ↔ Rolle: ',
        h('strong', { class: connected ? 'okc' : (bikeActive ? 'err' : 'muted') }, connected ? 'verbunden' : 'nicht verbunden'),
        !connected && !bikeActive ? ' – verbindet beim Start eines Radtrainings' : ''),
    );
    if (t.error) box.append(h('p', { class: 'err' }, t.error));
    if (loadError) box.append(h('p', { class: 'err' }, loadError));

    if (connected || t.telemetry) {
      const tel = t.telemetry || {};
      const powerW = tel.power_w ?? t.power_sensor?.power_w ?? null;
      const cadenceRpm = tel.cadence_rpm ?? t.power_sensor?.cadence_rpm ?? t.csc_sensor?.cadence_rpm ?? null;
      const speedKmh = tel.speed_kmh ?? t.csc_sensor?.speed_kmh ?? t.power_sensor?.speed_kmh ?? null;
      const rows = [
        row('Leistung', formatPower(powerW)),
        row('Trittfrequenz', formatCadence(cadenceRpm)),
        row('Geschwindigkeit', `${num(speedKmh)} km/h`),
      ];
      if (t.power_range) rows.push(row('Leistungsbereich', formatPowerRange(t.power_range)));
      if (t.inclination_range) rows.push(row('Steigungsbereich', formatInclinationRange(t.inclination_range)));
      box.append(h('table', null, h('tbody', null, rows)));
    }

    if (known && known.sim) {
      // Simulator: ohne gemerktes Gerät automatisch die simulierte Rolle (kein Suchen/Merken nötig)
      box.append(h('p', null, 'Simulierte Rolle (automatisch): ', h('strong', null, known.name || 'Rolle SIM')));
    } else if (known) {
      const parts = ['Rolle gemerkt: '];
      if (known.name) {
        parts.push(h('strong', null, known.name), ' (', h('span', { class: 'num' }, known.address), ')');
      } else {
        parts.push(h('span', { class: 'num' }, known.address));
      }
      box.append(h('p', null, ...parts));
    } else {
      box.append(h('p', { class: 'muted' }, 'Rolle: noch keine gemerkt'));
    }

    const scanBtn = h('button', {
      id: 'trainer-scan-btn',
      class: 'btn primary',
      type: 'button',
      disabled: scanning || busy || active,
      title: active ? 'Nicht während eines Trainings' : '',
      onclick: scan,
    }, scanning ? 'Suche läuft …' : 'Rolle suchen');

    const connectBtn = h('button', {
      id: 'trainer-connect-btn',
      class: 'btn',
      type: 'button',
      disabled: !known || connected || busy || scanning,
      title: !known ? 'Erst eine Rolle suchen und merken' : '',
      onclick: () => act(() => api.trainerConnect(), 'Rolle verbunden.'),
    }, 'Verbinden');

    const disconnectBtn = h('button', {
      id: 'trainer-disconnect-btn',
      class: 'btn',
      type: 'button',
      disabled: !connected || busy || scanning || bikeActive,
      title: bikeActive ? 'Nicht während eines Radtrainings' : '',
      onclick: () => act(() => api.trainerDisconnect(), 'Rolle getrennt.'),
    }, 'Trennen');

    const forgetBtn = h('button', {
      id: 'trainer-forget-btn',
      class: 'btn',
      type: 'button',
      disabled: !known || known.sim || connected || busy || scanning,
      title: connected ? 'Rolle zuerst trennen' : '',
      onclick: () => {
        if (!confirm('Gemerkte Rolle vergessen?')) return;
        void act(() => api.trainerForgetKnown(), 'Gemerkte Rolle vergessen.');
      },
    }, 'Vergessen');

    box.append(h('div', { class: 'row' }, scanBtn, connectBtn, disconnectBtn, forgetBtn));

    if (scanning) {
      box.append(h('p', { class: 'muted' }, 'Suche nach Bluetooth-Rollen läuft …'));
    }

    if (devices !== null) {
      if (!devices.length) {
        box.append(h('p', { class: 'muted' }, 'Keine Rolle gefunden. Rolle einschalten bzw. wecken, andere Apps trennen, dann erneut suchen.'));
      } else {
        for (const d of devices) {
          const services = Array.isArray(d.services) && d.services.length
            ? h('div', null, d.services.map((s) => h('span', { class: 'tag' }, serviceLabel(s))))
            : null;
          box.append(
            h('div', { class: 'row hrdev' },
              h('div', { class: 'grow' },
                h('strong', null, d.name || 'Unbenanntes Gerät'),
                h('div', { class: 'muted num' }, `${d.address} · Signal ${d.rssi == null ? '–' : `${d.rssi} dBm`}`),
                services),
              h('button', {
                class: 'btn go small',
                type: 'button',
                disabled: connected || busy || scanning,
                title: connected ? 'Rolle zuerst trennen' : '',
                onclick: () => act(
                  () => api.trainerSaveKnown(d.address, d.name || ''),
                  'Rolle gemerkt.',
                  () => { devices = null; },
                ),
              }, 'Merken')),
          );
        }
      }
    }
  }

  paint();
  const iv = setInterval(() => {
    if (!destroyed) void refresh(false);
  }, 3000);
  void refresh(true);

  return {
    destroy() {
      destroyed = true;
      clearInterval(iv);
    },
  };
}

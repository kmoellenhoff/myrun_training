// Software-Update (Laufband-Seite): Stand, Prüfen, Aktualisieren. Der Dienst legt nur eine Anforderungsdatei an;
// die root-Unit myrun-update.service führt aus (siehe docs/INSTALLATION.md). Nach dem Neustart verbindet sich die
// Seite von selbst wieder (Abfrage alle paar Sekunden) und zeigt das Ergebnis.
import { api } from '../api.js';
import { ctx } from '../ctx.js';
import { h, clear } from '../util.js';

const RESULT_TEXT = {
  ok: ['Update erfolgreich', 'okc'], up_to_date: ['Auf dem neuesten Stand', 'okc'],
  updates_available: ['Updates verfügbar', ''], rolled_back: ['Zurückgerollt (Update fehlgeschlagen)', 'err'],
  rollback_failed: ['Zurückrollen fehlgeschlagen – Eingreifen nötig', 'err'], aborted: ['Abgebrochen', 'err'],
  error: ['Fehler', 'err'],
};
const PHASE_TEXT = {
  starting: 'Start …', fetching: 'Neue Commits holen …', installing: 'Programm aktualisieren und installieren …',
  restarting: 'Dienst wird neu gestartet …', health: 'Gesundheitsprüfung nach dem Neustart …',
  rolling_back: 'Zurückrollen auf den alten Stand …',
};

export function mountUpdate(box, isTrainingActive) {
  let data = null, offline = false, waiting = false, busy = false, timer = null, dead = false, lastAction = null;

  function stamp(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('de-DE');
  }

  async function load() {
    try { data = await api.systemUpdate(); offline = false; } catch (e) {
      // Während des Neustarts antwortet der Dienst nicht: kein Fehler, weiter versuchen.
      offline = true;
      // 404: Die Oberfläche ist neuer als der laufende Dienst (Paket installiert, Dienst noch nicht neu gestartet).
      const msg = e && e.status === 404
        ? 'Der laufende Dienst kennt das Web-Update noch nicht – einmal neu starten: sudo systemctl restart myrun-training'
        : e.message;
      if (!data || data.error) data = { error: msg };
    }
    if (dead) return;
    // Fortschritt zeigen, solange etwas läuft oder der Dienst gerade neu startet; sonst seltener abfragen.
    const st = data && data.status;
    const active = offline && waiting || (data && data.running);
    if (waiting && !offline && st && !st.running && !data.request_pending) waiting = false;
    paint();
    clearTimeout(timer);
    timer = setTimeout(load, active || waiting ? 2000 : 15000);
  }

  async function start(fn, text) {
    if (busy) return;
    busy = true; paint();
    try { await fn(); waiting = true; lastAction = text; ctx.notify(text, 'ok'); } catch (e) { ctx.notify(e.message, 'error'); }
    busy = false;
    await load();
  }
  const check = () => start(() => api.systemUpdateCheck(), 'Prüfung gestartet.');
  const run = () => {
    const n = data && data.status && data.status.behind;
    if (!confirm('Software jetzt aktualisieren' + (n ? ` (${n} neue Commits)` : '') + '?\n\nDer Dienst wird neu gestartet; ein noch laufendes Band wird dabei gestoppt. '
      + 'Bei einem Fehler wird automatisch auf den alten Stand zurückgerollt.')) return;
    start(() => api.systemUpdateRun(), 'Update gestartet. Der Dienst startet gleich neu.');
  };

  function paint() {
    clear(box);
    if (!data || data.error) {
      box.append(h('p', { class: waiting ? 'muted' : 'err' }, waiting ? 'Dienst startet neu – verbinde …' : (data ? data.error : 'Lade …')));
      return;
    }
    const st = data.status;
    box.append(h('p', null, 'Version ', h('strong', null, data.version || '–'),
      st && st.current_commit ? [' · Commit ', h('strong', { class: 'num' }, st.current_commit), st.current_subject ? ` (${st.current_subject})` : ''] : ''));
    if (!data.available) {
      box.append(h('p', { class: 'muted' }, data.unavailable_text || 'Nicht verfügbar.'));
      return;
    }
    const training = !!isTrainingActive() || !!data.training_active;
    const running = !!data.running || waiting;
    if (offline && waiting) box.append(h('p', { class: 'banner warn' }, 'Der Dienst startet neu – die Seite verbindet sich automatisch wieder.'));
    if (data.request_stuck) box.append(h('p', { class: 'err' }, 'Die Update-Anforderung wird nicht bearbeitet. Prüfen: systemctl status myrun-update.path (siehe docs/FEHLERSUCHE.md).'));
    if (st && st.running) box.append(h('p', null, h('strong', null, PHASE_TEXT[st.phase] || 'Läuft …'), ` (${st.action === 'update' ? 'Update' : 'Prüfung'} seit ${stamp(st.started_at)})`));
    else if (running && !offline) box.append(h('p', { class: 'muted' }, 'Anforderung gesendet, warte auf den Update-Dienst …'));
    if (st && !st.running) {
      const [label, cls] = RESULT_TEXT[st.result] || [st.result || '–', ''];
      box.append(h('p', null, h('strong', { class: cls }, label), st.message ? ` – ${st.message}` : '', st.finished_at ? h('span', { class: 'muted' }, ` (${stamp(st.finished_at)})`) : ''));
      if (st.stale) box.append(h('p', { class: 'err' }, 'Der letzte Lauf wurde offenbar abgebrochen (kein Lebenszeichen).'));
      if (st.commits && st.commits.length) {
        box.append(h('p', null, `Neue Commits (${st.behind ?? st.commits.length})${st.commits_truncated ? ', die neuesten 20 gezeigt' : ''}:`),
          h('ul', null, st.commits.map((c) => h('li', null, h('span', { class: 'muted num' }, c.sha + ' '), c.subject))));
      }
      if (st.log && st.log.length && ['rolled_back', 'rollback_failed', 'error', 'aborted'].includes(st.result)) {
        box.append(h('details', null, h('summary', null, 'Log-Auszug'), h('pre', { class: 'muted', style: 'white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px' }, st.log.join('\n'))));
      }
    }
    if (data.status_error) box.append(h('p', { class: 'err' }, `Status nicht lesbar: ${data.status_error}`));
    const checkBtn = h('button', { class: 'btn', type: 'button', disabled: running || busy, onclick: check }, 'Auf Updates prüfen');
    const behind = st && !st.running && st.behind > 0 && st.ahead === 0;
    const runBtn = h('button', { class: 'btn primary', type: 'button', disabled: running || busy || training || !behind,
      title: training ? 'Nicht während eines Trainings' : (behind ? '' : 'Erst auf Updates prüfen'), onclick: run }, 'Aktualisieren');
    box.append(h('div', { class: 'row' }, checkBtn, runBtn));
    if (training) box.append(h('p', { class: 'muted' }, 'Während eines Trainings ist das Aktualisieren gesperrt.'));
  }

  load();
  return { destroy() { dead = true; clearTimeout(timer); } };
}

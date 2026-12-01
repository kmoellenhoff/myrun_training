// Transport und Galerie-Adressen für Aktivitätsfotos; die 3D-Module bleiben netzwerkfrei.
const q = encodeURIComponent;

export async function uploadActivityPhoto(blob, event, snapshot) {
  const params = new URLSearchParams({ load_id: snapshot.load_id, kind: event.kind });
  if (snapshot.run_id) params.set('run_id', snapshot.run_id);
  if (Number.isFinite(event.distance_m)) params.set('distance_m', event.distance_m);
  if (Number.isFinite(event.elapsed_s)) params.set('elapsed_s', event.elapsed_s);
  if (event.kind === 'poi' && event.label) params.set('label', event.label.replace(/[\x00-\x1f\x7f]/g, '').slice(0, 100));
  const res = await fetch(`/api/training/photo?${params}`, {
    method: 'POST', headers: { 'Content-Type': blob.type }, body: blob,
  });
  if (!res.ok) throw new Error(`Foto konnte nicht gespeichert werden (${res.status})`);
  return res.json();
}

export async function activityPhotos(user, run) {
  const res = await fetch(`/api/history/${q(user)}/${q(run)}/photos`);
  if (!res.ok) throw new Error(`Fotos konnten nicht geladen werden (${res.status})`);
  return res.json();
}

export function activityPhotoUrl(user, run, id, download = false) {
  return `/api/history/${q(user)}/${q(run)}/photos/${q(id)}${download ? '?download=1' : ''}`;
}

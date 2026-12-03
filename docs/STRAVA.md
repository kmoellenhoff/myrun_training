# Strava: Nachbearbeitung nach dem Lauf

Code: `src/myrun_training/strava.py` (Dienst), `src/myrun_training/web/strava_api.py` (Endpunkte), Haken in
`fit/garmin.py` (`on_uploaded`) und Oberfläche in `web/static/pages/users.js` (Profil → Strava) und `history.js`.
Schnittstellen: [WEB_API.md](WEB_API.md). Garmin-Seite: [GARMIN.md](GARMIN.md).

## Was passiert – und was nicht

Die Läufe kommen **nicht** von dieser App zu Strava, sondern über die bestehende Verbindung **Garmin Connect → Strava**
(die App lädt sie zu Garmin hoch, Garmin reicht sie weiter). Deshalb gibt es hier **keinen eigenen Upload**: ein zweiter
Upload erzeugte doppelte Aktivitäten.

Nach dem Lauf sucht der Pi die dort angekommene Aktivität und **bessert sie nach** (Strava API v3, `PUT /activities/{id}`):

| Feld | Inhalt |
|---|---|
| Name | Workout-Name, bei virtueller Strecke mit Route bzw. Insel, z. B. „Strecke ablaufen: Aschenküste“ |
| Beschreibung | „Laufband, virtuelle Strecke“, Insel und Route, Distanz, Höhenmeter, im Lauf **neu erhaltene Abzeichen** mit Namen |
| Sportart | `VirtualRun` („Virtueller Lauf“) |
| Trainer | an (`trainer: true`, Laufband/Rolle) |

Keine persönlichen Daten außer dem, was bei Strava ohnehin sichtbar ist (kein Nutzername, keine Adressen).

**Beschreibung: nur ergänzen, nie überschreiben.** Ist bei Strava schon Text vorhanden (vom Nutzer geschrieben oder
aus der Garmin-Synchronisierung), bleibt er unverändert; unser Block folgt darunter und beginnt mit der Zeile
„— myrun_training —“. Garmin-Text lässt sich vom Nutzertext nicht sicher unterscheiden, deshalb wird nie etwas
Fremdes gelöscht. Wiederholen („Bei Strava nachbessern“) ersetzt nur den eigenen Block, es entstehen keine Dopplungen.
Der **Name** wird dagegen gesetzt (auch bei Wiederholung).

**Keine Fotos:** Die öffentliche Strava-API bietet keinen Foto-Upload für Aktivitäten. Darum gibt es sie hier nicht
(Garmin bekommt weiter seine Bilder, siehe GARMIN.md; Strava übernimmt sie nicht).

## Einrichtung Schritt für Schritt

1. **Strava-API-App anlegen** (einmal je Installation): bei Strava angemeldet <https://www.strava.com/settings/api>
   öffnen und eine App anlegen (Name und Kategorie frei, Website z. B. `http://localhost`).
2. **Authorization Callback Domain** eintragen: genau der Hostname bzw. die IP, unter der du die Weboberfläche
   öffnest, **ohne** `http://` und **ohne** Port, z. B. `192.168.1.33` oder `laufband.local`. Die Oberfläche zeigt
   den passenden Wert im Strava-Block an (`location.hostname`). Wird die Oberfläche unter einer anderen Adresse geöffnet, muss diese dort stehen (das Feld nimmt nur einen Eintrag
   auf). Der Rücksprung ist ein Browser-Redirect auf `<Herkunft der Oberfläche>/api/strava/callback`.
3. **Client-ID und Client-Secret** von der Strava-Seite in der Oberfläche eintragen: **Einstellungen → Nutzer → Bearbeiten →
   Abschnitt „Strava“ → „App-Zugangsdaten speichern“**. Danach steht dort nur noch „hinterlegt“; die Werte werden nie
   wieder angezeigt oder von der API zurückgegeben. „App-Zugangsdaten löschen“ entfernt sie.
   *Warum im Profil?* Dort steht auch „Mit Strava verbinden“ und der Callback-Hinweis; die App-Daten brauchst du nur
   einmal für das erste Verbinden. Sie gelten für alle Nutzer der Installation.
   Alternativ (optional) in `config.toml` (liegt außerhalb des Repos, Rechte 640/600):
   ```toml
   [strava]
   client_id = "…"
   client_secret = "…"
   ```
   Die in der Oberfläche gespeicherten Werte haben Vorrang.
4. **Mit Strava verbinden** (je Nutzer): im Profil „Mit Strava verbinden“. Du wirst zu strava.com weitergeleitet,
   erlaubst beide Berechtigungen (`activity:read_all`, `activity:write`) und landest wieder in der Oberfläche. Der
   Status zeigt „verbunden“; fehlen Berechtigungen, steht „Berechtigungen fehlen – neu verbinden“.
5. **Schalter** „Nach dem Lauf bei Strava nachbessern“ einschalten (Standard aus) und speichern. Wirkt nach einem
   erfolgreichen Garmin-Upload (auch dieser kann automatisch laufen). Manuell: Historie → Lauf → **„Bei Strava
   nachbessern“** (auch ohne Schalter; nötig sind App-Daten und Verbindung).

Voraussetzung: Garmin → Strava ist im Garmin-Konto bzw. in Strava verbunden und Garmin gibt Läufe weiter.

## Ablauf im Hintergrund

Eigener Thread, unabhängig von Laufband und Engine. Garmin → Strava dauert oft 1–5 Minuten; deshalb bis zu **10
Versuche im Abstand von 60 s** (Konstanten `LOOKUP_ATTEMPTS`, `LOOKUP_INTERVAL_S` in `strava.py`). Je Versuch
`GET /athlete/activities` mit `after`/`before` ±10 Minuten um den Start. Zuordnung wie bei Garmin
(`match_activity`): Startzeit ±120 s **und** Dauer oder Distanz plausibel; bei **mehreren** gleich guten Kandidaten
wird nichts geändert („übersprungen“). Dann `GET /activities/{id}` (Beschreibung lesen) und `PUT /activities/{id}`.

Status je Lauf in `summary.json`: `strava {state: ok|pending|skipped|failed, activity_id, message, t}`; die Historie
zeigt ihn an. `skipped`: Schalter an, aber App/Verbindung fehlt, Lauf unter 30 s/20 m, oder Zuordnung mehrdeutig.
`failed` ist per Knopf wiederholbar.

**Rate-Limit:** Antwortet Strava mit HTTP 429, bricht der Lauf sofort ab und meldet „später erneut versuchen“
(`failed`, kein Wiederholen im Sekundentakt). Andere Fehler (Netz, 5xx) gelten bei der Suche als „noch nicht da“,
beim Schreiben als `failed`.

## Zugangsdaten und Sicherheit

- Ablage: `<data_dir>/secrets/.strava_app/app.json` (App) und `<data_dir>/secrets/<nutzer>/strava/tokens.json`;
  Verzeichnisse 700, Dateien 600, atomar geschrieben, Symlinks werden abgelehnt (wie bei Garmin).
- Client-Secret und Tokens stehen nie im Repo, nie in `summary.json`, nie in API-Antworten und nie im Log (Log-Schutz
  `register_secret`/`redact`; die Callback-Adresse mit `code`/`state` wird im Zugriffslog maskiert).
- OAuth-`state`: zufällig (256 Bit), an den Nutzer gebunden, 10 Minuten gültig, **einmalig**; falsch, abgelaufen
  oder wiederverwendet → HTTP 400 ohne Tausch. Die Rücksprungadresse (`redirect_uri`) wird aus der aktuellen
  Herkunft der Oberfläche gebildet und nur akzeptiert, wenn sie zum `Host`-Header passt (oder in
  `[web] allowed_origins` steht). Der Callback ist ein GET der Strava-Weiterleitung und braucht keinen Origin;
  alle schreibenden Endpunkte unterliegen weiter der Origin-Prüfung.
- Zugriffstoken laufen nach ca. 6 Stunden ab; der Refresh-Token wird automatisch genutzt, die erneuerten Tokens
  werden gespeichert. Lehnt Strava ab (z. B. Zugriff in Strava entzogen), steht „abgelehnt – neu verbinden“.
- **Trennen** löscht die Tokens und ruft bestmöglich `POST /oauth/deauthorize` bei Strava auf.
- Netzwerk nur zu `www.strava.com` (https, Timeout 15 s, keine Weiterleitungen). Bibliothek: `httpx`, bereits
  Abhängigkeit des Projekts – keine neue.
- Laufband, Engine, SafetyGuard und BLE sind unberührt.

## Hinweise

- **„Application/Status/Inactive“ (HTTP 403, beobachtet 01.12.2026):** Strava hat die API-App selbst deaktiviert, die
  Verbindung des Nutzers ist in Ordnung. Unter https://www.strava.com/settings/api prüfen, ob ein App-Symbol hochgeladen
  ist und alle Angaben vollständig sind; bleibt sie inaktiv, liegt es an Stravas Bedingung „API nur für Mitglieder“
  (kostenloses Konto). Neu verbinden hilft nicht; die App zeigt das so an.
- **Strava-API und Mitgliedschaft:** Strava verschärft die Bedingungen der API; der Nutzer weist darauf hin, dass sie
  künftig nur noch für Mitglieder (Abo) nutzbar sein soll. Das ist hier nicht geprüft – bitte die aktuellen
  Bedingungen unter <https://developers.strava.com> lesen. Neue API-Apps dürfen laut Strava zunächst nur das Konto
  des App-Besitzers verbinden; weitere Athleten erst nach Freigabe durch Strava.
- Die API-Nutzung ist rate-limitiert (kurzes und tägliches Limit); für einen Lauf braucht es wenige Aufrufe.
- Diese Anbindung ist **nicht mit einem echten Strava-Konto erprobt** (Stand 01.12.2026); getestet ist sie nur mit
  simuliertem HTTP (`tests/test_strava.py`).

## Radtraining

Radtrainings werden nach dem Garmin-Transfer als `VirtualRide` und Trainer-Aktivität nachgebessert. Bei der Suche
werden nur passende Lauf- beziehungsweise Rad-Sportarten berücksichtigt, damit zeitgleiche Aktivitäten nicht
verwechselt werden. Die Anbindung wurde mit simuliertem HTTP geprüft, nicht mit einem echten Konto.

# Auftrag: STOP = Pause in allen Trainings, Tempo-Grenze auch bei „ERG aus“ (Entscheidungen des Nutzers, 01.12.2026)

1. **Tempo-Begrenzung auch bei „ERG aus“** (alle Modi mit ERG-Schalter): Liegt das an der Konsole eingestellte Tempo über der
   wirksamen Grenze (Nutzer, global, Phase-0-Sperre), setzt die App es per 0x02 auf die Grenze zurück – auch wenn ERG aus ist
   (Hinweis wie bei ERG an, Wiederholung höchstens alle paar Sekunden, nur bei laufendem Band). Sonst sendet „ERG aus“ weiter
   nichts. „Nur beobachten“ nach Verbindungsverlust/Dienststart (AGENTS.md) bleibt **unverändert** (nicht Teil dieser
   Entscheidung).
2. **STOP-Knopf = Pause auch in normalen Workouts:** Der STOP-Knopf (global, `/api/stop`) sendet wie bisher sofort STOP
   (08 01) – das Band hält an –, das Training geht aber in **Pause** statt Abbruch. Fortsetzen wie nach einer Pause (Bestätigung,
   Sicherheitsabfrage wie beim Start), Beenden nur über „Training beenden“ mit Rückfrage. STOP ohne geladenes/aktives Training
   bleibt reiner STOP. Sicherheitsabbrüche (Gerätefehler, Sicherheitsschlüssel, nicht bestätigter STOP, 3 abgelehnte Befehle,
   Band läuft nach START nicht an) bleiben Abbrüche. Verbindungsverlust-Regeln unverändert.
3. **Beschriftung:** Der globale Knopf heißt künftig **„STOP / Pause“** (Wunsch des Nutzers), überall wo er erscheint
   (STOP-Leiste, 3D-Einblendung falls dort vorhanden, Doku/Screenshots). Größe/Farbe/Erreichbarkeit unverändert.

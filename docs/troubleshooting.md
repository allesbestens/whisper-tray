# Fehlerdiagnose

| Symptom | Prüfen |
| --- | --- |
| Kein Tray-Symbol | `gnome-extensions info appindicatorsupport@rgcjonas.gmail.com`; App im Anwendungsmenü öffnen. |
| `Strg+Alt+R` reagiert nicht | `setup.py verify`, unter GNOME Einstellungen die benutzerdefinierten Tastenkombinationen prüfen; als Gegenprobe aus dem Tray starten. |
| Aufnahmequelle fehlt oder ist stumm | `pactl list short sources` und `pactl get-default-sink`; Systemton benötigt den Monitor der aktiven Ausgabe. Die App fällt bei fehlendem Monitor nicht auf das Mikrofon zurück. |
| „Aufnahme nicht gestartet“ | Zielordner muss schreibbar, URL und Modell müssen gesetzt sein. Bei einer gerade gewechselten Audioquelle die Einstellungen erneut öffnen. |
| API liefert HTTP 4xx oder kein `text` | Vollständigen Pfad `/v1/audio/transcriptions` und exakte Modell-ID prüfen. Der Server muss WAV-Multipart und `vad_filter` akzeptieren; Authentifizierungsheader sind nicht konfigurierbar. |
| `tail -f` wartet | Die Datei ist zu Beginn leer. Der erste Audioblock benötigt bis zu etwa fünf Sekunden plus Serverlaufzeit. Stille liefert ggf. keinen Text. Pfad im Live-Status kontrollieren. |
| Rückstau, Sendefehler | Puffer und Rate im Live-Status ansehen. Die App hält die WAV-Blöcke lokal; nach Behebung **Letzte gepufferte Aufnahme fortsetzen** wählen. Die bereits angelegte Ausgabe vorher nicht bearbeiten oder verschieben. |
| Einzelne Textdopplung bleibt | Die Korrektur erfasst nur Wortanfänge an einem erzwungenen Schnitt zwischen zwei Blöcken; Fehler innerhalb eines Blocks und echte Wiederholungen bleiben stehen. |

Für einen lesenden Blick ins Benutzerjournal nach Meldungen des Desktop-Starters suchen, ohne Nutzeraudio erneut abzuspielen:

```sh
journalctl --user -t de.olaf.WhisperTray.desktop -n 40 --no-pager
```

Je nach Launcher kann der Journal-Identifier abweichen. Als Alternative lässt sich die App (wenn sie noch nicht läuft) über folgendes Kommando starten; es öffnet nur den Live-Status, keine Aufnahme:

```sh
/usr/bin/python3 "${XDG_DATA_HOME:-$HOME/.local/share}/whisper-tray/whisper_tray.py" --status
```

Keine privaten Serveradressen, Mitschnitte oder Transkripte in ein GitHub-Issue kopieren.

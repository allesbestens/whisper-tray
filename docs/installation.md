# Installation und Betrieb

## Voraussetzungen

- Linux, System-Python ab 3.10, PyGObject, GTK 3 und die AyatanaAppIndicator3-GI-Bindings.
- Für das Tray und die optionale Tastenkombination: GNOME mit aktiver AppIndicator-Erweiterung. Autostart nutzt XDG und startet erst bei der Desktop-Anmeldung.
- `pactl` (auf Manjaro aus `libpulse`), funktionierendes Pulse-Audioprotokoll (getestet: PipeWire-Pulse), FFmpeg mit Pulse-Eingabe, `curl` und `desktop-file-validate`.
- Ein erreichbarer Server mit `POST /v1/audio/transcriptions`. Der Client sendet WAV-Dateien als Multipart-Formular mit `model`, optional `language`, `response_format=json` und `vad_filter=true`. Erwartet wird ein JSON-Objekt mit einem Textfeld `text`. Kompatibilität wurde mit einer Faster-Whisper-basierten Implementierung geprüft, nicht mit jedem OpenAI-kompatiblen Server. Ein Server, der Authentifizierung verlangt, wird vom Client derzeit nicht direkt unterstützt.

Prüfen, was bereits installiert ist:

```sh
pacman -Q python python-gobject gtk3 libayatana-appindicator libpulse ffmpeg curl desktop-file-utils
pactl info
ffmpeg -hide_banner -h demuxer=pulse
gnome-extensions info appindicatorsupport@rgcjonas.gmail.com
```

Installiere fehlende Pakete über die Paketverwaltung. Aktiviere die GNOME-Erweiterung über die GNOME-Erweiterungsverwaltung, wenn sie vorhanden, aber deaktiviert ist. Bei bestehenden Audio-Setups nicht blind den laufenden Audio-Server austauschen.

## Neuinstallation

Im Projektordner:

```sh
/usr/bin/python3 setup.py install
```

Das legt die App und ihr Manifest unter `${XDG_DATA_HOME:-$HOME/.local/share}/whisper-tray/` und einen Anwendungsstarter unter `applications/` im selben XDG-Datenverzeichnis ab. Vorhandene App-Dateien werden nicht überschrieben. App-Menü: **Whisper-Transkription**.

Für die weiteren Befehle:

```sh
setup="${XDG_DATA_HOME:-$HOME/.local/share}/whisper-tray/setup.py"
/usr/bin/python3 "$setup" autostart-on  # optional
/usr/bin/python3 "$setup" hotkey-on     # optional: Strg+Alt+R
/usr/bin/python3 "$setup" verify
```

Hotkey und Autostart sind unabhängige Änderungen. Die Hotkey-Einrichtung prüft vorhandene benutzerdefinierte GNOME-Kürzel auf dieselbe Kombination und überschreibt sie nicht. Andere globale Tastenkombinationen können trotzdem in Konflikt stehen.

## Server und Einstellungen

Im Tray **Einstellungen …** öffnen. Für einen lokal laufenden Server auf Port 8000 wäre die URL `http://127.0.0.1:8000/v1/audio/transcriptions`. Keinen Platzhalter übernehmen, wenn der Server woanders läuft. Beispiel zum Nachsehen der IDs eines lokalen Servers, falls er diesen Endpunkt anbietet:

```sh
curl --fail --silent --show-error http://127.0.0.1:8000/v1/models
```

Konfigurationsort: `${XDG_CONFIG_HOME:-$HOME/.config}/whisper-tray/config.ini`. Siehe [Beispielkonfiguration](../examples/config.ini.example). Die App setzt Änderungen mit der nächsten Aufnahme um. Eine laufende Aufnahme behält ihre Einstellungen. Beim Fortsetzen werden die aktuellen Servereinstellungen verwendet; der Pfad des begonnenen Transkripts bleibt dabei gleich.

## Aktualisieren und zurückrollen

Kompatibel mit einer bestehenden Live-Installation, deren App-Dateien und Manifest vollständig und unverändert sind. Aufnahme beenden, Restpuffer abwarten, App im Tray **Beenden**. Dann aus dem Projektordner:

```sh
/usr/bin/python3 upgrade.py apply
```

Das Update sichert die vorherigen App-Dateien unter `${XDG_STATE_HOME:-$HOME/.local/state}/whisper-tray/backup-before-1.0.0/`. Dateien mit abweichendem Manifest und laufende Apps werden nicht überschrieben. Ein vorhandener Sicherungsordner wird ebenfalls nicht überschrieben. Konfiguration, Starter und Kürzel bleiben bestehen. Falls die alte Installation nur mit fest eingebauten Vorgaben lief und keine gespeicherte Serverkonfiguration hat, URL und Modell nach dem Update einmal eintragen.

Rückweg bei beendeter App:

```sh
/usr/bin/python3 "${XDG_STATE_HOME:-$HOME/.local/state}/whisper-tray/backup-before-1.0.0/upgrade.py" rollback
```

## Deinstallation

App beenden und optional eingerichtete Funktionen entfernen:

```sh
setup="${XDG_DATA_HOME:-$HOME/.local/share}/whisper-tray/setup.py"
/usr/bin/python3 "$setup" hotkey-off
/usr/bin/python3 "$setup" autostart-off
/usr/bin/python3 "$setup" uninstall
```

`uninstall` entfernt nur App und Starter. Transkripte, Konfiguration, lokale Audio-Puffer und Update-Sicherungen bleiben erhalten. Beachte bei eventuell ausstehenden Mitschnitten die [Datenschutzhinweise](../SECURITY.md).

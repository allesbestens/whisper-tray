# Whisper Tray für GNOME

Whisper Tray nimmt **den Systemton oder eine wählbare Audioquelle** auf und transkribiert sie beim Aufnehmen über einen OpenAI-kompatiblen Faster-Whisper-Server. Der Client läuft im GNOME-Tray und schreibt den Text blockweise in eine lokale UTF-8-Datei, die sich schon während der Aufnahme mit `tail -f` verfolgen lässt.

## Schnellstart auf Manjaro / Arch Linux

1. Voraussetzungen: GNOME mit **AppIndicator and KStatusNotifierItem Support**, ein funktionierender PipeWire-Pulse-Dienst sowie ein erreichbarer Transkriptionsserver. Prüfe die Client-Pakete:

   ```sh
   pacman -Q python python-gobject gtk3 libayatana-appindicator libpulse ffmpeg curl desktop-file-utils
   pactl info
   gnome-extensions info appindicatorsupport@rgcjonas.gmail.com
   ```

   Falls Pakete fehlen, installiere sie über die Paketverwaltung deiner Distribution. Auf Manjaro ist die GNOME-Erweiterung als `gnome-shell-extension-appindicator` paketiert. Der Client benötigt weder ein virtuelles Python-Environment noch PyPI-Pakete. Nähere Hinweise stehen in der [Installationsanleitung](docs/installation.md).

2. Repository klonen oder den Quellcode herunterladen und im Projektordner als normaler Benutzer ausführen:

   ```sh
   /usr/bin/python3 setup.py install
   ```

3. **Whisper-Transkription** im GNOME-Anwendungsmenü öffnen. Unter **Einstellungen** die vollständige URL `/v1/audio/transcriptions` und die exakte Modell-ID des eigenen Servers eintragen. Seinen Endpunkt ermittelt man aus der Serverkonfiguration, die Modell-ID ggf. über `GET /v1/models`. Bei einer neuen Installation sind URL und Modell bewusst nicht vorbelegt.

4. Optional **Strg+Alt+R** für Start/Stopp und den Start bei GNOME-Anmeldung einrichten:

   ```sh
   /usr/bin/python3 "$HOME/.local/share/whisper-tray/setup.py" hotkey-on
   /usr/bin/python3 "$HOME/.local/share/whisper-tray/setup.py" autostart-on
   /usr/bin/python3 "$HOME/.local/share/whisper-tray/setup.py" verify
   ```

## Bedienung

- Im Tray **Aufnahme starten** wählen oder **Strg+Alt+R** drücken. Standardquelle ist die aktive Systemausgabe. In den Einstellungen kannst du stattdessen das Standardmikrofon oder eine bestimmte PipeWire-Quelle auswählen. Das beim Start gewählte Gerät bleibt bis zum Stopp fest.
- **Live-Status …** zeigt die Ausgabedatei, die wartenden Audiosekunden und das Transkriptionstempo. `1×` bedeutet eine Audiosekunde pro Sekunde Anfragezeit; Leerlauf geht nicht in den Wert ein.
- Die Datei `YYYYMMDD-hhmmss.txt` wird zum Start im eingestellten Zielordner angelegt, standardmäßig in `~/Transkripte`. Pfad aus dem Live-Status kopieren und mitlesen:

  ```sh
  tail -n +1 -f -- "/pfad/zur/Transkriptdatei.txt"
  ```

- Nochmals **Strg+Alt+R** oder **Aufnahme stoppen** leert den Restpuffer. Jeder erkannte Block wird an dieselbe Datei angehängt; bitte die Datei nicht während der Ausgabe bearbeiten oder verschieben.
- Nach einem Serverfehler setzt **Letzte gepufferte Aufnahme fortsetzen** die Verarbeitung im selben Transkript fort. Der Autostart allein nimmt nichts auf.

## Dokumentation

- [Installation, Konfiguration, Update und Rückweg](docs/installation.md)
- [Architektur, Blockgrenzen und Dateiformat](docs/architecture.md)
- [Fehlerdiagnose](docs/troubleshooting.md)
- [Entwicklungs- und Testanleitung](docs/development.md)
- [Datenschutz und Sicherheitsgrenzen](SECURITY.md)
- [Änderungsverlauf](CHANGELOG.md)

Entwickelt und mit GNOME Wayland auf Manjaro getestet. Der Server ist nicht Teil des Projekts.

## Lizenz

Whisper Tray steht unter der [MIT-Lizenz](LICENSE).

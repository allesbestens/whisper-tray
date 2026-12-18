# Entwicklung und Tests

## Schneller Prüflauf ohne Audiohardware oder Whisper-Server

```sh
bash scripts/check.sh
```

Der Befehl prüft Python-Syntax (einschließlich Python-3.10-Grammatik), Bash-Syntax, die lokalen Dokumentationslinks und die Kernlogik: lückenlose PCM-Aufteilung, Pausenschnitt, Korrektur an Blockgrenzen, echte Wiederholungen und Fortsetzen ohne doppelten Upload. Derselbe Offline-Prüflauf ist in GitHub Actions vorgesehen. CI benötigt weder eine Serveradresse noch Geheimnisse.

## Isolierte Desktop- und Servertests

Führe diese Befehle aus dem Projektordner aus. Zusätzlich nötig: Xvfb (`xvfb-run`), `xprop`, D-Bus (`dbus-run-session`) sowie PipeWire, WirePlumber und `paplay`. `PYTHONPATH` zeigt auf das Projekt, weil die Tests unter `tests/` liegen.

```sh
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  xvfb-run -a dbus-run-session -- /usr/bin/python3 tests/test_metrics.py
```

Für den Ende-zu-Ende-Test werden eine freigegebene Testinstanz und **synthetisches oder öffentliches Probeaudio** mit dem Wort „Deutsch“ am Anfang und „Bahnhof“ nach Sekunde 30 erwartet. Zur Reproduktion können die Commons-Dateien [De-Deutsch.ogg](https://commons.wikimedia.org/wiki/File:De-Deutsch.ogg) und [De-Bahnhof.ogg](https://commons.wikimedia.org/wiki/File:De-Bahnhof.ogg) verwendet werden. Deren Lizenzbedingungen sind auf den Dateiseiten angegeben; Audiodateien werden nicht mitgeliefert. Nach Herunterladen der beiden Dateien lässt sich ein Testclip wie folgt erzeugen:

```sh
ffmpeg -i deutsch.ogg -i bahnhof.ogg \
  -filter_complex '[0:a]aformat=sample_rates=16000:channel_layouts=mono,adelay=1000,apad=whole_dur=39[a];[1:a]aformat=sample_rates=16000:channel_layouts=mono,adelay=35000[b];[a][b]amix=inputs=2:duration=first:normalize=0' \
  -c:a flac fixture.flac
```

`WHISPER_TEST_ENDPOINT` und `WHISPER_TEST_MODEL` im aufrufenden Terminal auf die Testinstanz setzen, dann:

```sh
xvfb-run -a dbus-run-session -- bash tests/test_isolated.sh "$PWD/fixture.flac"
```

Das Skript verwendet private XDG-Pfade und einen eigenen PipeWire-Graphen mit einem virtuellen Sink. Es testet laufendes `tail -f`, ein Wort jenseits der 30-Sekunden-Marke sowie Ausfall und Fortsetzung. Es sendet den Testclip tatsächlich an die konfigurierte Testinstanz. Keine private Audioaufnahme dafür verwenden.

Installation/Upgrade/Rückweg können separat mit einem entpackten Vorgängerpaket, das App-Manifest und Live-Backend unterstützt, geprüft werden:

```sh
dbus-run-session -- bash tests/test_upgrade.sh /pfad/zur/alten-version
```

Bei Änderungen an Installation oder Hotkey nie die eigene laufende PipeWire- oder GNOME-Sitzung als Testfixture verwenden. Die isolierten Tests ersetzen keine Sichtprüfung des echten GNOME-Panels oder des physischen Tastendrucks.

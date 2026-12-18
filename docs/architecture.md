# Wie Whisper Tray arbeitet

```text
PipeWire/Pulse-Quelle
  -> FFmpeg (16 kHz, mono, PCM16)
  -> fortlaufende Aufnahme + blockweiser lokaler WAV-Puffer
  -> unabhängiger Worker: kurze Dateien in Aufnahme-Reihenfolge an Whisper
  -> bestätigter Text pro Block im Puffer
  -> Grenzkorrektur -> Text an dieselbe TXT-Datei anhängen
```

`whisper_tray.py` verwaltet GNOME-Oberfläche, Einstellungen, Audioquellen und den HTTP-Aufruf. `whisper_live.py` enthält den Aufnahme- und Transkriptionsworker sowie Puffer, Dateiausgabe und Blockgrenzen. `setup.py` und `upgrade.py` verwalten die Installation im Benutzerverzeichnis.

## Aufnahme und Blockgrenzen

Zu Beginn wird aus `pactl` die konkrete Quelle ermittelt. Auf dem Systemton-Pfad ist das der Monitor des aktuellen Standard-Ausgabegeräts. FFmpeg liefert ohne Unterbrechung Audiodaten; ein anderer Thread sendet fertige Blöcke sequenziell an den Server. Der erste Block ist höchstens 5 Sekunden, spätere Blöcke höchstens 10 Sekunden. Das Ende wird im letzten 1,5-Sekunden-Fenster möglichst auf eine kurze, leise Stelle gelegt. Der Rest geht ohne Audioüberlappung oder absichtliches Verwerfen an den nächsten Block.

Ein Punkt an einer erzwungenen Blockgrenze ist nicht unbedingt ein Satzende. Im gekennzeichneten harten Schnitt wird ein passendes letztes Wort bis zum nächsten Block zurückgehalten. Beginnt dieser mit einer längeren Form desselben Wortanfangs, kann der offene Wortanfang entfallen (`Werk.` + `Werkstatt` → `Werkstatt`). Identische Wiederholungen, Einschnitte in einer erkannten Pause und Fehler innerhalb eines einzelnen Blocks werden nicht geändert. Das Verfahren ist eine Heuristik und kann bei ähnlichen echten Wortfolgen irren; es benutzt keine Wort-Zeitstempel.

## Live-Datei und Wiederaufnahme

Die TXT-Datei wird exklusiv angelegt, nie bei Stopp ausgetauscht. Die Namenszeit ist lokal und stammt vom Aufnahmestart. Bei einer Namenskollision wird die nächste freie Sekundenbezeichnung verwendet. Erkannte UTF-8-Abschnitte werden angehängt und synchronisiert; `tail -f` bleibt auf derselben Datei. Ein zurückgehaltenes Schlusswort erscheint unter Umständen erst mit dem nächsten Block oder beim Stopp.

Unter `${XDG_STATE_HOME:-$HOME/.local/state}/whisper-tray/live/` liegen lokale WAVs, bestätigter Text, Schnittart und die Identität der TXT-Datei bis zur erfolgreichen Finalisierung. Bei erneuter Verarbeitung werden bestätigte Blöcke nicht erneut gesendet. Der Client vergleicht den schon geschriebenen Byte-Präfix mit den erwarteten Fragmenten, sodass eine unterbrochene Teilzeile ergänzt werden kann, ohne bereits geschriebene Teile zu verdoppeln. Eine ersetzte Datei oder ein unpassender Inhalt führt zu einem Fehler statt zu blindem Überschreiben.

## Puffer und Rate

Der Puffer umfasst aktuelle, laufende und wartende Blöcke in Audiosekunden. Bei 300 ausstehenden Sekunden wird die Aufnahme angehalten, nicht der Puffer verworfen. Das getrennte Aufnahmelimit beträgt standardmäßig 60 Minuten. Serverfehler werden pro Block bis zu dreimal versucht; eine abgebrochene Aufnahme lässt sich über das Tray fortsetzen. Die Anzeige der Rate berechnet Audiosekunden geteilt durch Anfragezeit über bis zu fünf erfolgreiche Blöcke, nicht über die gesamte Aufnahmezeit.

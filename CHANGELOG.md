# Änderungen

## 1.0.0

- GNOME-Tray für Systemton, Mikrofon oder eine feste PipeWire-Quelle; optionaler Hotkey und Login-Autostart.
- Blockweise Transkription über einen OpenAI-kompatiblen Whisper-Endpunkt, lokaler Audio-Puffer und Wiederaufnahme nach Serverfehlern.
- Fortlaufende Ausgabe für `tail -f` ab Aufnahmestart; Live-Status mit Puffer und Transkriptionstempo.
- Pausenschnitte und vorsichtige Korrektur von Wortfragmenten an harten Blockgrenzen, ohne identische Wiederholungen zu entfernen.
- Neuinstallation, Update mit Sicherung und Rückweg. Server und Modell sind im Repository nicht vorbelegt.

# Datenschutz und Sicherheit

- Die App zeichnet erst nach manueller Aktivierung auf. Die Konfiguration enthält keine voreingestellte Serververbindung. Während einer Aufnahme werden WAV-Blöcke an den in den Einstellungen ausgewählten Server gesendet.
- Nutze nur einen vertrauenswürdigen Server. HTTP ist unverschlüsselt; wenn der Server HTTPS anbietet, verwende HTTPS. Der Client sendet direkt an den Endpunkt und folgt keinen Weiterleitungen. Der Server kann Audio unabhängig von diesem Client speichern oder protokollieren.
- Der lokale Datenträger enthält die Textdatei und bis zum erfolgreichen Abschluss WAV-Blöcke. Fehlgeschlagene Aufnahmen können Audio im Puffer zurücklassen. Die App erzeugt sensible Dateien mit privaten UNIX-Modi, ersetzt aber keine Verschlüsselung und kontrolliert nicht die Berechtigungen bereits bestehender übergeordneter Verzeichnisse.
- Veröffentliche keine privaten Endpoint-Adressen, Aufnahmen, Transkripte, Zugangsdaten oder ungekürzte Logs in GitHub-Issues oder Commits.
- Melde eine Sicherheitslücke vertraulich an den Repository-Inhaber. Melde sie nicht zusammen mit echten Nutzerdaten.

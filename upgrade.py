#!/usr/bin/python3
"""Update a manifest-managed Whisper Tray installation and retain its backup."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HOME = Path.home()
DEST = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share') / 'whisper-tray'
BACKUP = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'whisper-tray' / 'backup-before-1.0.0'
BEFORE = AFTER = ('whisper_live.py', 'whisper_tray.py', 'README.md', 'setup.py')
MANIFEST = 'manifest.json'


def hashed(data):
    return {name: sha256(content).hexdigest() for name, content in data.items() if name != MANIFEST}


def read_checked(directory, names):
    files = {}
    for name in (*names, MANIFEST):
        f = directory / name
        if not f.is_file() or f.is_symlink():
            raise ValueError(f'Keine reguläre Datei: {f}')
        files[name] = f.read_bytes()
    if json.loads(files[MANIFEST]) != hashed(files):
        raise ValueError(f'Manifest oder App-Dateien verändert: {directory}')
    return files


def require_idle():
    answer = subprocess.check_output([
        'gdbus', 'call', '--session', '--dest', 'org.freedesktop.DBus',
        '--object-path', '/org/freedesktop/DBus', '--method', 'org.freedesktop.DBus.NameHasOwner',
        'de.olaf.WhisperTray',
    ], encoding='utf-8', timeout=10).strip()
    if answer != '(false,)':
        raise RuntimeError('Whisper Tray läuft. Bitte nach der Transkription im Tray beenden; nichts geändert.')


def replace(path, data):
    fd, temp = tempfile.mkstemp(dir=DEST, prefix='.whisper-update-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp, 0o644)
        os.replace(temp, path)
        if path.read_bytes() != data:
            raise RuntimeError(f'Lesekontrolle fehlgeschlagen: {path}')
    finally:
        Path(temp).unlink(missing_ok=True)


def switch(old, new):
    require_idle()
    applied = []
    try:
        for name, data in new.items():
            if old.get(name) == data:
                continue
            applied.append(name)
            replace(DEST / name, data)
        for name in old.keys() - new.keys():
            applied.append(name)
            (DEST / name).unlink()
        if read_checked(DEST, tuple(new.keys() - {MANIFEST})) != new:
            raise RuntimeError('Installationsdateien stimmen nicht mit dem Paket überein.')
    except Exception:
        for name in reversed(applied):
            if name in old:
                replace(DEST / name, old[name])
            else:
                (DEST / name).unlink(missing_ok=True)
        raise


def apply():
    require_idle()
    if os.path.lexists(BACKUP):
        raise RuntimeError('Sicherungsordner existiert bereits; nichts geändert.')
    old = read_checked(DEST, BEFORE)
    new = {name: (HERE / name).read_bytes() for name in AFTER}
    after = json.dumps(hashed(new), sort_keys=True).encode()
    new[MANIFEST] = after
    if old == new:
        print('Dieses Paket ist bereits installiert; nichts geändert.')
        return
    BACKUP.mkdir(mode=0o700, parents=True)
    for name, data in old.items():
        with (BACKUP / name).open('xb') as f:
            f.write(data)
    for name, data in {'after.json': after, 'upgrade.py': (HERE / 'upgrade.py').read_bytes()}.items():
        with (BACKUP / name).open('xb') as f:
            f.write(data)
    if read_checked(BACKUP, BEFORE) != old:
        raise RuntimeError('Sicherung konnte nicht verifiziert werden; App unverändert.')
    switch(old, new)
    print(f'Whisper Tray aktualisiert: {DEST}; Sicherung: {BACKUP}')


def rollback():
    require_idle()
    old = read_checked(BACKUP, BEFORE)
    new = read_checked(DEST, AFTER)
    if new[MANIFEST] != (BACKUP / 'after.json').read_bytes():
        raise RuntimeError('Das installierte Paket passt nicht zur Sicherung; nichts geändert.')
    switch(new, old)
    print(f'Vorherige Version wiederhergestellt: {DEST}. Einstellungen und Transkripte blieben unangetastet.')


if __name__ == '__main__':
    try:
        os.umask(0o077)
        if sys.argv[1:] == ['apply']:
            apply()
        elif sys.argv[1:] == ['rollback']:
            rollback()
        else:
            raise ValueError('Aufruf: upgrade.py apply|rollback')
    except Exception as exc:
        sys.exit(str(exc))

#!/usr/bin/python3
"""Install/remove the app and its optional GNOME integrations independently."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

APP = 'de.olaf.WhisperTray'
BASE = 'org.gnome.settings-daemon.plugins.media-keys'
SLOT = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/whisper-tray/'
KEY = '<Control><Alt>r'
HOME = Path.home()
DATA = Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share')
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
DOCDIR = Path(__file__).resolve().parent
DEST = DATA / 'whisper-tray'
LAUNCHER = DATA / 'applications' / f'{APP}.desktop'
AUTOSTART = CONFIG / 'autostart' / f'{APP}.desktop'
APP_ARGS = ['/usr/bin/python3', str(DEST / 'whisper_tray.py')]
KEY_VALUES = {'name': 'Whisper: Aufnahme starten/stoppen', 'command': shlex.join(APP_ARGS + ['--toggle']), 'binding': KEY}


def desktop(auto):
    def quote(arg):
        escaped = ''.join('\\' + c if c in '\\"`$' else c for c in arg).replace('%', '%%')
        return '"' + escaped.replace('\\', '\\\\') + '"'
    exe = ' '.join(quote(arg) for arg in (APP_ARGS if auto else APP_ARGS + ['--settings']))
    return ('[Desktop Entry]\nType=Application\nName=Whisper-Transkription\n'
            'Comment=Systemton oder Mikrofon transkribieren\nIcon=audio-input-microphone\n'
            f'Exec={exe}\nTerminal=false\nStartupNotify=false\n'
            + ('OnlyShowIn=GNOME;\nX-GNOME-Autostart-enabled=true\n' if auto else 'Categories=AudioVideo;\n')).encode()


def create(path, content):
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    with path.open('xb') as handle:
        handle.write(content)
    if path.read_bytes() != content:
        raise RuntimeError(f'Lesekontrolle fehlgeschlagen: {path}')
    print(f'Angelegt: {path}')


def remove_matching(path, content):
    if not path.exists():
        return
    if path.is_symlink() or path.read_bytes() != content:
        raise RuntimeError(f'Nicht gelöscht: {path} weicht vom erwarteten Inhalt ab.')
    path.unlink()
    if path.exists():
        raise RuntimeError(f'Noch vorhanden: {path}')
    print(f'Entfernt: {path}')


def digest(content):
    return hashlib.sha256(content).hexdigest()


def install():
    names = ('whisper_tray.py', 'setup.py', 'README.md', 'whisper_live.py')
    package = {name: (DOCDIR / name).read_bytes() for name in names}
    manifest = json.dumps({name: digest(data) for name, data in package.items()}, sort_keys=True).encode()
    if os.path.lexists(DEST) or os.path.lexists(LAUNCHER):
        raise RuntimeError(f'Keine Installation: {DEST} oder {LAUNCHER} existiert bereits.')
    files = {DEST / name: data for name, data in package.items()} | {DEST / 'manifest.json': manifest, LAUNCHER: desktop(False)}
    done = []
    try:
        for path, content in files.items():
            create(path, content)
            done.append(path)
        subprocess.run(['desktop-file-validate', str(LAUNCHER)], check=True)
    except Exception:
        for path in reversed(done):
            remove_matching(path, files[path])
        if DEST.is_dir() and not any(DEST.iterdir()):
            DEST.rmdir()
        raise


def uninstall():
    if AUTOSTART.exists():
        raise RuntimeError('Zuerst autostart-off ausführen.')
    if SLOT in settings()[0].get_strv('custom-keybindings'):
        raise RuntimeError('Zuerst hotkey-off ausführen.')
    manifest_path = DEST / 'manifest.json'
    manifest = manifest_path.read_bytes()
    recorded = json.loads(manifest)
    names = {'whisper_tray.py', 'README.md', 'setup.py', 'whisper_live.py'}
    if set(recorded) != names or {p.name for p in DEST.iterdir()} != names | {manifest_path.name}:
        raise RuntimeError('Unerwartete Dateien im App-Ordner. Nichts gelöscht.')
    contents = {name: (DEST / name).read_bytes() for name in names}
    if any((DEST / name).is_symlink() or digest(contents[name]) != recorded[name] for name in names):
        raise RuntimeError('Mindestens eine App-Datei wurde geändert. Nichts gelöscht.')
    remove_matching(LAUNCHER, desktop(False))
    for name, data in contents.items():
        remove_matching(DEST / name, data)
    remove_matching(manifest_path, manifest)
    DEST.rmdir()


def settings():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gio, Gtk
    parent = Gio.Settings.new(BASE)
    schema = BASE + '.custom-keybinding'
    child = Gio.Settings.new_with_path(schema, SLOT)
    return parent, child, lambda slot: Gio.Settings.new_with_path(schema, slot), Gio.Settings.sync, Gtk.accelerator_parse


def set_hotkey(enable):
    parent, child, other, sync, accelerator = settings()
    key = 'custom-keybindings'
    before = parent.get_strv(key)
    if enable:
        for used in before:
            if used != SLOT and accelerator(other(used).get_string('binding')) == accelerator(KEY):
                raise RuntimeError(f'{KEY} wird bereits von {used} verwendet.')
        if SLOT in before or any(child.get_user_value(k) is not None for k in KEY_VALUES):
            raise RuntimeError('Der vorgesehene GNOME-Eintrag ist schon belegt; nichts geändert.')
        if not parent.is_writable(key) or not all(child.is_writable(k) for k in KEY_VALUES):
            raise RuntimeError('Die GNOME-Einstellungen sind nicht schreibbar.')
        try:
            for k, value in KEY_VALUES.items():
                if not child.set_string(k, value):
                    raise RuntimeError(f'GNOME hat {k} abgelehnt.')
            if not parent.set_strv(key, before + [SLOT]):
                raise RuntimeError('GNOME hat die Hotkey-Liste abgelehnt.')
            sync()
            if parent.get_strv(key) != before + [SLOT] or any(child.get_string(k) != v for k, v in KEY_VALUES.items()):
                raise RuntimeError('Hotkey konnte nicht zurückgelesen werden.')
        except Exception:
            parent.set_strv(key, [x for x in parent.get_strv(key) if x != SLOT])
            for k in KEY_VALUES:
                child.reset(k)
            sync()
            raise
    else:
        if SLOT not in before:
            return
        if any(child.get_string(k) != v for k, v in KEY_VALUES.items()):
            raise RuntimeError('Der eigene Hotkey wurde geändert und wird nicht automatisch gelöscht.')
        if not parent.set_strv(key, [x for x in before if x != SLOT]):
            raise RuntimeError('GNOME hat die Hotkey-Liste abgelehnt.')
        for k in KEY_VALUES:
            child.reset(k)
        sync()
        if SLOT in parent.get_strv(key) or any(child.get_user_value(k) is not None for k in KEY_VALUES):
            raise RuntimeError('Entfernen des Hotkeys konnte nicht verifiziert werden.')
    print(f'GNOME-Hotkey {KEY}: {"eingetragen" if enable else "entfernt"}; andere Einträge bleiben erhalten.')


def verify():
    parent, child, *_ = settings()
    launcher_ok = LAUNCHER.is_file() and LAUNCHER.read_bytes() == desktop(False)
    autostart_ok = AUTOSTART.is_file() and AUTOSTART.read_bytes() == desktop(True)
    hotkey_ok = SLOT in parent.get_strv('custom-keybindings') and all(child.get_string(k) == v for k, v in KEY_VALUES.items())
    app_ok = all((DEST / name).is_file() for name in ('whisper_tray.py', 'whisper_live.py'))
    print(f'App: {app_ok}; Starter: {launcher_ok}; Autostart: {autostart_ok}; Hotkey: {hotkey_ok}')


def main():
    if len(sys.argv) != 2:
        raise ValueError('Aufruf: setup.py install|autostart-on|autostart-off|hotkey-on|hotkey-off|verify|uninstall')
    action = sys.argv[1]
    options = {'install': install, 'autostart-on': lambda: create(AUTOSTART, desktop(True)),
               'autostart-off': lambda: remove_matching(AUTOSTART, desktop(True)), 'hotkey-on': lambda: set_hotkey(True),
               'hotkey-off': lambda: set_hotkey(False), 'verify': verify, 'uninstall': uninstall}
    if action not in options:
        raise ValueError(f'Unbekannte Aktion: {action}')
    if action in ('autostart-on', 'hotkey-on') and not (DEST / 'whisper_tray.py').is_file():
        raise ValueError('Zuerst install ausführen.')
    options[action]()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.exit(str(exc))

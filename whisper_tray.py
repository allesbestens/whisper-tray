#!/usr/bin/python3
"""GNOME indicator for explicitly triggered audio transcription."""
import configparser
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
from whisper_live import BUFFER_SECONDS, LiveRun, spool_dirs

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import AyatanaAppIndicator3 as Indicator, Gio, GLib, Gtk

APP = 'de.olaf.WhisperTray'
NAME = 'Whisper-Transkription'
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'whisper-tray' / 'config.ini'
PENDING = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'whisper-tray' / 'live'
DEFAULT = dict(url='', model='', language='de',
               source='@monitor', output=str(Path.home() / 'Transkripte'), max_minutes='60')


def validate(config):
    if not config['url'] or not config['model']:
        raise ValueError('Bitte Server-URL und Modell-ID in den Einstellungen angeben.')
    address = urlsplit(config['url'])
    if (address.scheme not in ('http', 'https') or not address.hostname or address.username is not None
            or address.password is not None or address.fragment or any(c.isspace() for c in config['url'])):
        raise ValueError('Server-URL: HTTP(S) ohne Zugangsdaten und ohne Fragment angeben.')
    if not config['source']:
        raise ValueError('Audioquelle darf nicht leer sein.')
    if not Path(config['output']).expanduser().is_absolute():
        raise ValueError('Bitte einen absoluten Zielordner angeben.')
    if not config['max_minutes'].isdigit() or not 1 <= int(config['max_minutes']) <= 720:
        raise ValueError('Die maximale Aufnahmedauer muss zwischen 1 und 720 Minuten liegen.')
    return config


def read_config():
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(CONFIG, encoding='utf-8')
    return DEFAULT | dict(parser['whisper']) if parser.has_section('whisper') else DEFAULT.copy()


def update_config(config):
    parser = configparser.ConfigParser(interpolation=None)
    parser['whisper'] = validate(config)
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=CONFIG.parent, prefix='.config-')
    temp = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            parser.write(handle)
        os.replace(temp, CONFIG)
    finally:
        temp.unlink(missing_ok=True)


def command(argv, timeout=5):
    result = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8',
                            errors='replace', timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[:450] or f'{argv[0]}: Exitcode {result.returncode}')
    return result.stdout


def devices(kind):
    return json.loads(command(['pactl', '-f', 'json', 'list', kind]))


def resolve_source(source):
    if source == '@monitor':
        sink_name = command(['pactl', 'get-default-sink']).strip()
        source = next((x.get('monitor_source') for x in devices('sinks') if x['name'] == sink_name), None)
        if not source:
            raise RuntimeError('Kein Monitor für die aktuelle Standardausgabe gefunden.')
    elif source == '@input':
        source = command(['pactl', 'get-default-source']).strip()
    if source not in {x['name'] for x in devices('sources')}:
        raise RuntimeError('Ausgewählte Audioquelle nicht verfügbar. Bitte Einstellungen prüfen.')
    return source


def transcribe(path, config):
    # curl's form parser has its own quoting syntax, separate from shell quoting.
    filename = str(path).replace('\\', '\\\\').replace('"', '\\"')
    args = ['curl', '-q', '--silent', '--show-error', '--fail', '--noproxy', '*', '--globoff',
            '--proto', '=http,https', '--connect-timeout', '8', '--max-time', '45',
            '--form', f'file=@"{filename}";type=audio/wav;filename=audio.wav',
            '--form-string', f'model={config["model"]}', '--form-string', 'response_format=json',
            '--form-string', 'vad_filter=true']
    if config['language']:
        args += ['--form-string', f'language={config["language"]}']
    data = json.loads(command(args + ['--url', config['url']], timeout=48))
    if not isinstance(data, dict) or not isinstance(data.get('text'), str):
        raise ValueError('Der Server hat kein JSON-Textfeld „text“ geliefert.')
    return data['text'].strip()


class Tray(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.active_run = None
        self.dialog = None
        self.status_window = None
        self.last_result = 'Noch keine Aufnahme in dieser Sitzung.'
        self.icon_name = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name(NAME)
        self.hold()
        self.indicator = Indicator.Indicator.new(APP, 'audio-input-microphone', Indicator.IndicatorCategory.APPLICATION_STATUS)
        self.menu = Gtk.Menu()
        self.status_item = self.item('Bereit')
        self.metrics_item = self.item('Puffer leer · Rate —')
        self.item('Live-Status …', self.show_status)
        self.toggle_item = self.item('Aufnahme starten', self.toggle)
        self.retry_item = self.item('Letzte gepufferte Aufnahme fortsetzen', self.retry)
        self.item('Einstellungen …', self.settings)
        self.item('Transkriptordner öffnen', self.open_output)
        self.quit_item = self.item('Beenden', self.request_quit)
        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
        self.refresh()
        GLib.timeout_add(250, self.tick)

    def item(self, title, callback=None):
        item = Gtk.MenuItem(label=title)
        item.set_sensitive(callback is not None)
        if callback:
            item.connect('activate', lambda _item: callback())
        self.menu.append(item)
        return item

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        actions = {(): lambda: None, ('--toggle',): self.toggle, ('--settings',): self.settings,
                   ('--quit',): self.request_quit, ('--status',): self.show_status, ('--retry',): self.retry}
        action = actions.get(tuple(args))
        if action is None:
            return 2
        action()
        return 0

    def tell(self, title, text, error=False):
        print(f'{title}: {text}', file=sys.stderr, flush=True)
        note = Gio.Notification.new(title)
        note.set_body(text)
        if error:
            note.set_priority(Gio.NotificationPriority.HIGH)
        self.send_notification('whisper-status', note)

    def tick(self):
        if self.active_run:
            self.refresh()
        return GLib.SOURCE_CONTINUE

    def refresh(self):
        stats = self.active_run.snapshot() if self.active_run else None
        acquiring = stats and stats['acquiring'] and not stats['stop_reason']
        rate = f"{stats['speed']:.2f}×" if stats and stats['speed'] is not None else '—'
        pending = stats['buffered'] if stats else 0.0
        load = min(1, pending / BUFFER_SECONDS)
        if not stats:
            mode = 'Bereit'
        elif acquiring:
            mode = 'Aufnahme + Live-Transkription' if not stats['error'] else 'Aufnahme · Sendefehler'
        elif stats['acquiring']:
            mode = 'Aufnahme wird beendet'
        else:
            mode = 'Restpuffer wird transkribiert'
        metrics = f'Puffer: {pending:.1f}/{BUFFER_SECONDS} s ({load:.0%}) · Rate: {rate}'
        self.status_item.set_label(mode)
        self.metrics_item.set_label(metrics)
        label = 'Aufnahme stoppen' if acquiring else 'Aufnahme starten' if not self.active_run else 'Bitte warten …'
        self.toggle_item.set_label(label)
        self.toggle_item.set_sensitive(bool(acquiring or not self.active_run))
        self.retry_item.set_sensitive(not self.active_run and bool(spool_dirs(PENDING)))
        self.quit_item.set_sensitive(not self.active_run)
        icon = 'media-record' if acquiring else 'audio-input-microphone'
        if self.icon_name != icon:
            self.indicator.set_icon_full(icon, mode)
            self.icon_name = icon
        if self.status_window:
            self.status_mode.set_text(mode)
            self.status_bar.set_fraction(load)
            self.status_bar.set_text(f'{pending:.1f} s von {BUFFER_SECONDS} s ({load:.0%})')
            self.status_rate.set_text(f'Transkriptionsrate: {rate} Echtzeit')
            path = stats.get('target') if stats else None
            self.status_path.set_text(f'Datei: {path}' if path else '')
            if stats:
                in_flight = ' · Ein Block wird gesendet' if stats['inflight'] else ''
                self.status_counts.set_text(f"Aufgenommen: {stats['captured']:.1f} s  ·  Transkribiert: {stats['done']:.1f} s" + in_flight)
                self.status_details.set_text(stats['error'] or stats['stop_reason'])
            else:
                self.status_counts.set_text('')
                self.status_details.set_text(self.last_result)
            self.status_toggle.set_label(label)
            self.status_toggle.set_sensitive(bool(acquiring or not self.active_run))

    def show_status(self):
        if self.status_window:
            self.status_window.present()
            return
        win = Gtk.Window(application=self, title=NAME + ' – Live-Status', default_width=450)
        self.status_window = win
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, border_width=16)
        win.add(panel)
        self.status_mode = Gtk.Label(xalign=0)
        self.status_bar = Gtk.ProgressBar(show_text=True)
        self.status_rate = Gtk.Label(xalign=0)
        self.status_counts = Gtk.Label(xalign=0, wrap=True)
        self.status_details = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.status_path = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.status_toggle = Gtk.Button()
        self.status_toggle.connect('clicked', lambda _: self.toggle())
        for widget in (self.status_mode, self.status_bar, self.status_rate, self.status_counts,
                       self.status_path, self.status_details, self.status_toggle):
            panel.pack_start(widget, False, False, 0)
        win.connect('destroy', lambda _: setattr(self, 'status_window', None))
        win.show_all()
        self.refresh()
        win.present()

    def toggle(self):
        if self.active_run:
            self.active_run.stop()
        else:
            try:
                config = validate(read_config())
                source = resolve_source(config['source'])
                self.active_run = LiveRun.start(PENDING, source, config, transcribe, self.live_completed)
            except Exception as exc:
                self.tell('Aufnahme nicht gestartet', str(exc), True)
                return
            self.tell('Aufnahme gestartet', f'Datei: {self.active_run.output.path}')
        self.refresh()

    def retry(self):
        if self.active_run:
            return
        try:
            candidates = spool_dirs(PENDING)
            if candidates:
                self.active_run = LiveRun.recover(candidates[-1], validate(read_config()), transcribe,
                                                  self.live_completed)
                self.refresh()
        except Exception as exc:
            self.tell('Fortsetzen fehlgeschlagen', str(exc), True)

    def live_completed(self, run, target, details):
        GLib.idle_add(self.completed, run, target, details)

    def completed(self, run, target, details):
        if self.active_run is not run:
            return GLib.SOURCE_REMOVE
        self.active_run = None
        self.last_result = str(target) + (f'\n{details}' if details else '') if target else details
        self.refresh()
        if target:
            self.tell('Transkript gespeichert', self.last_result)
        else:
            self.tell('Transkription unvollständig', self.last_result, True)
        return GLib.SOURCE_REMOVE

    def open_output(self):
        try:
            folder = Path(read_config()['output']).expanduser()
            if not folder.is_absolute():
                raise ValueError('Bitte einen absoluten Zielordner angeben.')
            if not folder.is_dir():
                raise ValueError(f'Noch kein Transkriptordner vorhanden: {folder}')
            Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        except Exception as exc:
            self.tell('Ordner nicht geöffnet', str(exc), True)

    def request_quit(self):
        if self.active_run:
            self.tell('Whisper ist beschäftigt', 'Zuerst die Aufnahme beenden und die Transkription abwarten.')
        else:
            self.quit()

    def settings(self):
        if self.dialog is not None:
            self.dialog.present()
            return
        try:
            config = read_config()
            warning = ''
        except Exception as exc:
            config = DEFAULT.copy()
            warning = f'Konfigurationsdatei nicht gelesen: {exc}\nSpeichern ersetzt die ungültige Datei.'
        dialog = self.dialog = Gtk.Dialog(title=NAME + ' – Einstellungen', application=self)
        dialog.set_default_size(620, -1)
        dialog.add_button('Abbrechen', Gtk.ResponseType.CANCEL)
        dialog.add_button('Speichern', Gtk.ResponseType.OK)
        grid = Gtk.Grid(row_spacing=8, column_spacing=12, border_width=14)
        dialog.get_content_area().add(grid)
        fields = {}
        keys = [('source', 'Audioquelle'), ('output', 'Zielordner'), ('url', 'Server-URL'), ('model', 'Modell'),
                ('language', 'Sprache (leer = automatisch)'), ('max_minutes', 'Aufnahmelimit (Minuten)')]
        for row, (key, label) in enumerate(keys):
            grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
            if key == 'source':
                widget = Gtk.ComboBoxText()
                widget.append('@monitor', 'Aktuelle Standardausgabe (Systemton)')
                widget.append('@input', 'Aktuelle Standardeingabe')
                ids = {'@monitor', '@input'}
                try:
                    for device in devices('sources'):
                        name = device['name']
                        widget.append(name, device.get('description') or name)
                        ids.add(name)
                except Exception as exc:
                    warning += f'\nQuellenliste nicht verfügbar: {exc}'
                if config[key] not in ids:
                    widget.append(config[key], f'{config[key]} (derzeit nicht verfügbar)')
                widget.set_active_id(config[key])
            else:
                widget = Gtk.Entry(text=config[key], hexpand=True)
                if key == 'url':
                    widget.set_placeholder_text('http://127.0.0.1:8000/v1/audio/transcriptions')
                elif key == 'model':
                    widget.set_placeholder_text('Modell-ID aus /v1/models')
            fields[key] = widget
            grid.attach(widget, 1, row, 1, 1)
        help_text = Gtk.Label(label='Audioblöcke werden während der Aufnahme gesendet. HTTP ist unverschlüsselt.\n'
                                   'Änderungen gelten ab der nächsten Aufnahme.', xalign=0, wrap=True)
        grid.attach(help_text, 0, len(keys), 2, 1)
        error_label = Gtk.Label(label=warning, xalign=0, wrap=True, selectable=True)
        grid.attach(error_label, 0, len(keys) + 1, 2, 1)

        def response(_dialog, result):
            if result == Gtk.ResponseType.OK:
                try:
                    update_config({key: (widget.get_active_id() if key == 'source' else widget.get_text().strip())
                                   for key, widget in fields.items()})
                except Exception as exc:
                    error_label.set_text(str(exc))
                    return
            self.dialog = None
            dialog.destroy()

        dialog.connect('response', response)
        dialog.show_all()
        dialog.present()


if __name__ == '__main__':
    if '--help' in sys.argv[1:]:
        print('whisper_tray.py [--toggle | --settings | --status | --retry | --quit]')
        sys.exit(0)
    os.umask(0o077)
    sys.exit(Tray().run(sys.argv))

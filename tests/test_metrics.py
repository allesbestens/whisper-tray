#!/usr/bin/python3
"""Isolated checks for recovery bookkeeping and the visible GTK metrics."""
from datetime import datetime
from pathlib import Path
import os
import tempfile
import threading
from types import SimpleNamespace
import wave

from whisper_live import BUFFER_SECONDS, SAMPLE_RATE, LiveRun, Transcript
from whisper_tray import Tray


def check_recovery():
    with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
        directory = Path(temp) / ('20261218-163000_' + 'a' * 32)
        directory.mkdir()
        for n in (0, 1):
            with wave.open(str(directory / f'{n:06}.wav'), 'wb') as audio:
                audio.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
                audio.writeframes(b'\0\0' * SAMPLE_RATE)
        (directory / '000000.txt').write_text('bereits bestätigt', encoding='utf-8')
        output = Path(temp) / 'output'
        output.mkdir()
        collision = output / '20261218-163000.txt'
        collision.write_text('existierende Datei', encoding='utf-8')
        dest = Transcript.restore_or_create(directory, datetime(2026, 12, 18, 16, 30), {'output': str(output)})
        assert dest.path.name == '20261218-163001.txt'
        identity = dest.path.stat().st_ino
        with dest.path.open('ab') as f:
            f.write('bereits bestä'.encode('utf-8')[:-1])  # interrupted mid-UTF-8 character
        done = threading.Event()
        requests, final = [], []

        def request(path, config):
            requests.append(path.name)
            return 'erneut verarbeitet'

        def complete(run, path, details):
            final.append((path, run.snapshot(), details))
            done.set()

        LiveRun.recover(directory, {'output': str(Path(temp) / 'anderes Ziel')}, request, complete)
        assert done.wait(4), 'recovery did not finish'
        assert requests == ['000001.wav'], requests
        assert final[0][0] == dest.path and final[0][1]['done'] == 2 and final[0][1]['buffered'] == 0
        assert dest.path.read_text(encoding='utf-8') == 'bereits bestätigt\nerneut verarbeitet\n'
        assert dest.path.stat().st_ino == identity and not directory.exists()
        assert collision.read_text(encoding='utf-8') == 'existierende Datei'
        assert not (Path(temp) / 'anderes Ziel').exists()
        print('Geprüft: partieller UTF-8-Block ohne Duplikat repariert; alte Datei nicht überschrieben; Inode behalten.')


def check_ui():
    tray = Tray()
    assert tray.register()
    tray.active_run = SimpleNamespace(snapshot=lambda: dict(captured=42.5, done=5, buffered=37.5,
                                  speed=1.7, inflight=True, acquiring=True, stop_reason='', error=''))
    tray.show_status()
    assert tray.status_bar.get_fraction() == 37.5 / BUFFER_SECONDS
    assert tray.status_bar.get_text().startswith('37.5 s von ')
    assert tray.status_rate.get_text() == 'Transkriptionsrate: 1.70× Echtzeit'
    assert '37.5' in tray.metrics_item.get_label() and '1.70×' in tray.metrics_item.get_label()
    print('Geprüft: GTK-Balken und Tray-Text zeigen 37,5 s Puffer und 1,70× als Testwerte.')
    tray.status_window.destroy()
    tray.quit()


if __name__ == '__main__':
    check_recovery()
    check_ui()

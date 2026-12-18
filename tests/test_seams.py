#!/usr/bin/python3
"""Deterministic tests for PCM cuts and append-only boundary correction."""
from io import BytesIO
import os
from pathlib import Path
import struct
import tempfile
import threading
from types import SimpleNamespace
import wave

from whisper_live import BoundaryJoiner, LiveRun, SAMPLE_RATE, SEAM_VERSION, atomic_text, select_cut


def pcm(value, ms):
    return struct.pack('<h', value) * (SAMPLE_RATE * ms // 1000)


def test_pauses(root):
    voice = pcm(1000, 5000)
    assert select_cut(voice) == (len(voice), 'hard')
    before = pcm(1000, 4080)
    silence = pcm(0, 220)
    phrase = before + silence + pcm(1300, 700)
    offset, cut = select_cut(phrase)
    assert cut == 'quiet' and len(before) < offset < len(before + silence)
    too_short = before + pcm(0, 80) + pcm(1300, 840)
    assert select_cut(too_short) == (len(too_short), 'hard')
    audio = phrase + pcm(1400, 10300) + pcm(0, 400) + pcm(1600, 2100)
    folder = root / ('20261218-170000_' + 'a' * 32)
    folder.mkdir()
    run = LiveRun(folder, {}, None, None)
    run.acquiring = True
    run.process = SimpleNamespace(stdout=BytesIO(audio), wait=lambda: 0)
    with tempfile.TemporaryFile(dir=root) as log:
        run.capture(log)
    assert run.captured == len(audio) // 2 and not run.capture_error
    reconstructed = bytearray()
    cuts = []
    for path, frames in run.blocks:
        with wave.open(str(path), 'rb') as wav:
            reconstructed.extend(wav.readframes(frames))
        cuts.append(path.with_suffix('.cut').read_text())
    assert reconstructed == audio and cuts == ['quiet', 'hard', 'end'], cuts
    print('PCM: Pause gewählt, kurzer Pegelabfall ignoriert, harter Rückfall und Rest geprüft; kein Sample verloren.')


def test_joiner():
    def run(parts):
        out = []
        joiner = BoundaryJoiner(out.append)
        for text, cut in parts:
            joiner.block(text, cut)
        joiner.finish_pending()
        return ''.join(out)

    out = []
    joiner = BoundaryJoiner(out.append)
    joiner.block('Heute besuchen wir Werk.', 'hard')
    assert ''.join(out) == 'Heute besuchen wir'
    joiner.block('Werkstatt und Lager.', 'end')
    assert ''.join(out) == 'Heute besuchen wir\nWerkstatt und Lager.\n'
    assert run([('Werk.', 'hard'), ('Werkstatt', 'end')]) == 'Werkstatt\n'
    assert run([('Das ist sehr', 'hard'), ('sehr wichtig.', 'end')]) == 'Das ist sehr\nsehr wichtig.\n'
    assert run([('Das ist sehr,', 'hard'), ('sehr wichtig.', 'end')]) == 'Das ist sehr,\nsehr wichtig.\n'
    assert run([('Das ist das Werk.', 'quiet'), ('Werkstatt und Lager sind getrennt.', 'end')]) == 'Das ist das Werk.\nWerkstatt und Lager sind getrennt.\n'
    assert run([('Werk!', 'hard'), ('Werkstatt', 'end')]) == 'Werk!\nWerkstatt\n'
    assert run([('Werk.', 'hard'), ('', 'quiet'), ('Werkstatt', 'end')]) == 'Werk.\nWerkstatt\n'
    assert run([('Geh zum Werk.', 'hard')]) == 'Geh zum Werk.\n'
    assert run([('Werk.Werkstatt', 'end')]) == 'Werk.Werkstatt\n'
    print('Ausgabe: Werk. + Werkstatt bereinigt; echte Wiederholungen, Ruhegrenze und Blockinneres unverändert.')


def test_resume(root):
    folder = root / ('20261218-170001_' + 'b' * 32)
    folder.mkdir()
    atomic_text(folder / SEAM_VERSION, '')
    result_dir = root / 'result'
    run = LiveRun(folder, {'output': str(result_dir)}, None, None)
    from whisper_live import Transcript
    target = Transcript.restore_or_create(folder, run.stamp, run.config)
    target.append_fragment('Heute besuchen wir')  # committed body; previous tail was held
    ino = target.path.stat().st_ino
    for n, cut in enumerate(('hard', 'end')):
        path = folder / f'{n:06}.wav'
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
            wav.writeframes(pcm(0, 100))
        atomic_text(path.with_suffix('.cut'), cut)
    atomic_text(folder / '000000.txt', 'Heute besuchen wir Werk.')
    done = threading.Event()
    requests, status = [], []

    def request(path, config):
        requests.append(path.name)
        return 'Werkstatt und Lager.'

    def completed(run, path, info):
        status.append((path, info))
        done.set()

    LiveRun.recover(folder, run.config, request, completed)
    assert done.wait(5)
    assert status[0][0] == target.path, status
    assert requests == ['000001.wav'] and target.path.stat().st_ino == ino
    assert target.path.read_text() == 'Heute besuchen wir\nWerkstatt und Lager.\n'
    assert not folder.exists()
    print('Fortsetzen: bereits geschriebener Text und Inode behalten, kein doppelter Upload und keine doppelte Ausgabe.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as tmp:
        test_pauses(Path(tmp))
        test_joiner()
        test_resume(Path(tmp))

"""Disk-backed, ordered audio blocks for the GNOME Whisper tray."""
from array import array
from collections import deque
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4
import wave

SAMPLE_RATE = 16000
SAMPLE_BYTES = 2
FIRST_SECONDS = 5
BLOCK_SECONDS = 10
BUFFER_SECONDS = 300
STAMP = '%Y%m%d-%H%M%S'
SESSION_NAME = re.compile(r'^(\d{8}-\d{6})_[0-9a-f]{32}$')
BLOCK_NAME = re.compile(r'^\d{6}\.wav$')
SEAM_VERSION = 'cutter-v1'
PAUSE_LOOKBACK_MS = 1500
PAUSE_FRAME_MS = 20
PAUSE_MIN_MS = 160
PAUSE_PEAK = 600  # linear amplitude, signed PCM16 full scale is 32768
PAUSE_RMS = 200
TRAILING_WORD = re.compile(r'(?<![\w-])([^\W\d_]{4,})([-.…]?)$')
LEADING_WORD = re.compile(r'^([^\W\d_]+)(?=$|[\s.,!?;:…])')


def select_cut(data):
    """At the hard block limit, prefer the latest pause; return its byte offset."""
    frame = SAMPLE_RATE * PAUSE_FRAME_MS // 1000
    quiet_needed = PAUSE_MIN_MS // PAUSE_FRAME_MS
    window = SAMPLE_RATE * PAUSE_LOOKBACK_MS // 1000
    offset = max(0, len(data) // SAMPLE_BYTES - window)
    samples = array('h')
    samples.frombytes(data[offset * SAMPLE_BYTES:])
    if sys.byteorder != 'little':
        samples.byteswap()
    best = streak = 0
    for end in range(frame, len(samples) + 1, frame):
        chunk = samples[end - frame:end]
        if max(map(abs, chunk)) <= PAUSE_PEAK and sum(x * x for x in chunk) <= frame * PAUSE_RMS ** 2:
            streak += 1
            if streak >= quiet_needed:
                best = offset + end - quiet_needed * frame // 2
        else:
            streak = 0
    return (best * SAMPLE_BYTES, 'quiet') if best else (len(data), 'hard')


class BoundaryJoiner:
    """Hold only a candidate final word across a hard cut; never edit published text."""
    def __init__(self, emit):
        self.emit = emit
        self.pending = None

    def finish_pending(self, next_text=''):
        if self.pending is None:
            return
        tail, token, has_prefix = self.pending
        self.pending = None
        following = LEADING_WORD.match(next_text)
        next_word = following[1].casefold() if following else ''
        stem = token.casefold()
        if next_word.startswith(stem) and len(next_word) - len(stem) >= 3:
            if has_prefix:
                self.emit('\n')
        else:
            self.emit(tail + '\n')

    def block(self, raw, cut):
        text = raw.strip()
        self.finish_pending(text)
        if not text:
            return
        candidate = TRAILING_WORD.search(text) if cut == 'hard' else None
        if not candidate:
            self.emit(text + '\n')
            return
        prefix = text[:candidate.start()].rstrip()
        if prefix:
            self.emit(prefix)
        self.pending = (text[len(prefix):], candidate[1], bool(prefix))


def atomic_text(path, value):
    fd, filename = tempfile.mkstemp(prefix='.part-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


class Transcript:
    """Append to the original inode; on recovery reconcile the acknowledged prefix."""
    def __init__(self, path, dev, ino):
        self.path, self.dev, self.ino = path, dev, ino
        self.offset = 0

    @classmethod
    def restore_or_create(cls, directory, stamp, config):
        marker = directory / 'output.json'
        if os.path.lexists(marker):
            record = json.loads(marker.read_text(encoding='utf-8'))
            target = cls(Path(record['path']), record['dev'], record['ino'])
            os.close(target.open())
            return target
        folder = Path(config['output']).expanduser().resolve()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        while True:
            path = folder / f'{stamp.strftime(STAMP)}.txt'
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                stamp += timedelta(seconds=1)
                continue
            with os.fdopen(fd, 'wb') as handle:
                data = os.fstat(handle.fileno())
                os.fsync(handle.fileno())
            atomic_text(marker, json.dumps(dict(path=str(path), dev=data.st_dev, ino=data.st_ino)))
            return cls(path, data.st_dev, data.st_ino)

    def open(self):
        fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino) != (self.dev, self.ino):
                raise ValueError(f'Transkriptdatei wurde ersetzt: {self.path}')
        except Exception:
            os.close(fd)
            raise
        return fd

    def append(self, text):
        normalized = text.strip()
        if normalized:
            self.append_fragment(normalized + '\n')

    def append_fragment(self, fragment):
        data = fragment.encode('utf-8')
        if not data:
            return
        fd = self.open()
        try:
            size = os.fstat(fd).st_size
            existing = os.pread(fd, len(data), self.offset)
            if size < self.offset or not data.startswith(existing):
                raise ValueError(f'Transkriptdatei wurde verändert: {self.path}')
            if len(existing) < len(data):
                if size != self.offset + len(existing):
                    raise ValueError(f'Transkriptdatei hat unerwartete Daten: {self.path}')
                pending = memoryview(data)[len(existing):]
                while pending:
                    written = os.write(fd, pending)
                    if written == 0:
                        raise OSError(f'Transkript konnte nicht geschrieben werden: {self.path}')
                    pending = pending[written:]
                os.fsync(fd)
            self.offset += len(data)
        finally:
            os.close(fd)

    def finish(self):
        fd = self.open()
        try:
            if os.fstat(fd).st_size != self.offset:
                raise ValueError(f'Transkriptdatei hat unerwartete Daten: {self.path}')
            os.fsync(fd)
        finally:
            os.close(fd)
        return self.path


def spool_dirs(root):
    return sorted(p for p in root.glob('*') if SESSION_NAME.fullmatch(p.name) and p.is_dir()
                  and not p.is_symlink() and not (p / 'done').exists()
                  and any(BLOCK_NAME.fullmatch(f.name) for f in p.iterdir()))


class LiveRun:
    def __init__(self, directory, config, request, completed):
        match = SESSION_NAME.fullmatch(directory.name)
        self.stamp = datetime.strptime(match[1], STAMP)
        self.folder = directory
        self.config = config
        self.request = request
        self.output = None
        self.completed = completed
        self.cv = threading.Condition()
        self.blocks = []
        self.captured = 0
        self.transcribed = 0
        self.inflight = False
        self.samples = deque(maxlen=5)
        self.process = None
        self.acquiring = False
        self.stop_reason = ''
        self.capture_error = ''
        self.net_message = ''
        self.terminal_error = ''
        self.timer = None

    @classmethod
    def start(cls, root, source, config, request, completed):
        directory = root / (datetime.now().strftime(STAMP) + '_' + uuid4().hex)
        directory.mkdir(mode=0o700, parents=True)
        run = cls(directory, config, request, completed)
        log = tempfile.TemporaryFile(dir=directory)
        try:
            run.output = Transcript.restore_or_create(directory, run.stamp, config)
            atomic_text(directory / SEAM_VERSION, '')
            run.process = subprocess.Popen([
                'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-f', 'pulse', '-name', 'Whisper-Transkription', '-i', source,
                '-t', str(int(config['max_minutes']) * 60), '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE),
                '-c:a', 'pcm_s16le', '-f', 's16le', '-flush_packets', '1', 'pipe:1',
            ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log)
        except Exception as exc:
            log.close()
            (directory / SEAM_VERSION).unlink(missing_ok=True)
            (directory / 'output.json').unlink(missing_ok=True)
            directory.rmdir()
            if run.output:
                raise RuntimeError(f'{exc} · Leere Ausgabedatei: {run.output.path}') from exc
            raise
        run.acquiring = True
        threading.Thread(target=run.capture, args=(log,), daemon=True).start()
        run.start_worker()
        return run

    @classmethod
    def recover(cls, directory, config, request, completed):
        run = cls(directory, config, request, completed)
        for path in sorted(directory.iterdir()):
            if not BLOCK_NAME.fullmatch(path.name):
                continue
            with wave.open(str(path), 'rb') as wav:
                frames = wav.getnframes()
            run.blocks.append((path, frames))
            run.captured += frames
            if path.with_suffix('.txt').is_file():
                run.transcribed += frames
        if not run.blocks:
            raise ValueError('Keine Audioblöcke im Puffer.')
        run.output = Transcript.restore_or_create(directory, run.stamp, config)
        run.start_worker()
        return run

    def start_worker(self):
        threading.Thread(target=self.worker, daemon=True).start()

    def snapshot(self):
        with self.cv:
            speed = (sum(n for n, _ in self.samples) / sum(s for _, s in self.samples)
                     if self.samples else None)
            return dict(captured=self.captured / SAMPLE_RATE, done=self.transcribed / SAMPLE_RATE,
                        buffered=max(0, self.captured - self.transcribed) / SAMPLE_RATE,
                        speed=speed, inflight=self.inflight, acquiring=self.acquiring,
                        stop_reason=self.stop_reason, error=self.terminal_error or self.net_message,
                        target=self.output.path)

    def stop(self, reason='Aufnahme gestoppt'):
        with self.cv:
            if not self.acquiring or self.stop_reason:
                return
            self.stop_reason = reason
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            self.timer = threading.Timer(5, self.kill)
            self.timer.daemon = True
            self.timer.start()

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()

    def queue_block(self, data, cut):
        # Only this producer appends blocks; publication follows a complete WAV write.
        path = self.folder / f'{len(self.blocks):06}.wav'
        tmp = path.with_suffix('.part')
        try:
            with tmp.open('xb') as handle:
                with wave.open(handle, 'wb') as wav:
                    wav.setparams((1, SAMPLE_BYTES, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
                    wav.writeframes(data)
                handle.flush()
                os.fsync(handle.fileno())
            atomic_text(path.with_suffix('.cut'), cut)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        with self.cv:
            self.blocks.append((path, len(data) // SAMPLE_BYTES))
            self.cv.notify_all()

    def capture(self, log):
        data = bytearray()
        goal = FIRST_SECONDS * SAMPLE_RATE * SAMPLE_BYTES
        frames = 0
        process = self.process
        try:
            with process.stdout as stream:
                while block := stream.read(min(goal - len(data), SAMPLE_RATE * SAMPLE_BYTES // 5)):
                    data.extend(block)
                    frames += len(block)
                    with self.cv:
                        self.captured = frames // SAMPLE_BYTES
                        full = self.captured - self.transcribed >= BUFFER_SECONDS * SAMPLE_RATE
                    if full:
                        self.stop('Puffergrenze erreicht; Aufnahme gestoppt')
                    if len(data) == goal:
                        offset, cut = select_cut(data)
                        self.queue_block(data[:offset], cut)
                        del data[:offset]
                        goal = BLOCK_SECONDS * SAMPLE_RATE * SAMPLE_BYTES
            if len(data) >= SAMPLE_BYTES:
                self.queue_block(data[:len(data) - len(data) % SAMPLE_BYTES], 'end')
            code = process.wait()
            with self.cv:
                if code == 0 and not self.stop_reason:
                    self.stop_reason = 'Aufnahme beendet (Quelle oder Zeitlimit)'
            if code != 0 and not (self.stop_reason and code in (255, -signal.SIGINT)):
                log.seek(0)
                self.capture_error = log.read(600).decode('utf-8', 'replace').strip() or f'FFmpeg: Exitcode {code}'
        except Exception as exc:
            self.capture_error = str(exc)
            self.kill()
            process.wait()
        finally:
            log.close()
            if self.timer:
                self.timer.cancel()
            with self.cv:
                self.acquiring = False
                self.cv.notify_all()

    def send(self, path, frames):
        for attempt in range(3):
            with self.cv:
                self.inflight = True
            start = time.monotonic()
            try:
                text = self.request(path, self.config)
            except Exception as exc:
                with self.cv:
                    self.inflight = False
                    self.net_message = f'Block {int(path.stem) + 1}: {exc}'
                if attempt == 2:
                    raise RuntimeError(self.net_message) from exc
                time.sleep(attempt + 1)
                continue
            elapsed = max(time.monotonic() - start, 0.001)
            atomic_text(path.with_suffix('.txt'), text)
            with self.cv:
                self.samples.append((frames / SAMPLE_RATE, elapsed))
                self.transcribed += frames
                self.inflight = False
                self.net_message = ''
            print(f'Block {int(path.stem) + 1} fertig: {frames / SAMPLE_RATE:.2f} s in '
                  f'{elapsed:.2f} s, Rate {frames / SAMPLE_RATE / elapsed:.2f}×', flush=True)
            return

    def worker(self):
        index = 0
        target = None
        info = ''
        joiner = BoundaryJoiner(self.output.append_fragment) if (self.folder / SEAM_VERSION).is_file() else None
        try:
            while True:
                with self.cv:
                    self.cv.wait_for(lambda: index < len(self.blocks) or not self.acquiring)
                    if index == len(self.blocks):
                        break
                    path, frames = self.blocks[index]
                ack = path.with_suffix('.txt')
                if not ack.is_file():
                    self.send(path, frames)
                text = ack.read_text(encoding='utf-8')
                if joiner:
                    cut = path.with_suffix('.cut').read_text(encoding='utf-8')
                    if cut not in ('quiet', 'hard', 'end'):
                        raise ValueError(f'Unbekannte Schnittmarkierung für {path.name}.')
                    joiner.block(text, cut)
                else:
                    self.output.append(text)  # unfinished spool from before the seam update
                index += 1
            if joiner:
                joiner.finish_pending()
            if self.capture_error:
                raise RuntimeError(f'Aufnahme unterbrochen: {self.capture_error}')
            finished = self.output.finish()
            atomic_text(self.folder / 'done', '')
            target = finished
            info = self.stop_reason
            if not self.output.offset:
                reason = 'Kein Text erkannt.' if self.blocks else 'Keine Audiodaten aufgenommen.'
                info = '\n'.join(filter(None, [info, reason]))
            try:
                for path, _ in self.blocks:
                    path.unlink()
                    path.with_suffix('.txt').unlink()
                    path.with_suffix('.cut').unlink(missing_ok=True)
                (self.folder / SEAM_VERSION).unlink(missing_ok=True)
                (self.folder / 'output.json').unlink()
                (self.folder / 'done').unlink()
                self.folder.rmdir()
            except OSError as exc:
                info += f'\nLokale Reste: {exc}'
        except Exception as exc:
            with self.cv:
                self.inflight = False
                self.terminal_error = str(exc)
                self.cv.wait_for(lambda: not self.acquiring)
            info = f'{exc}\nBisherige Ausgabedatei: {self.output.path}'
            if self.blocks:
                info += f'\nLokale Blöcke: {self.folder}'
        self.completed(self, target, info)

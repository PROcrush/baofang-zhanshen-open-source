"""Optional offline Mandarin draft from an installed Soundfolio runtime.

Only decoded mono samples cross into the model process.  No audio, text or
credentials are written to disk, and missing/uncertain results are abstentions.
"""
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import time


RATE = 16000
MAX_SECONDS = 1200
WINDOW_SECONDS = 9
HAN = re.compile(r'[\u3400-\u9fff]')
FILLERS = frozenset('啊呀啦哎诶嘿哈哦嗯喔哇哟呜咿噢耶嘻嘟哒吧唔')
MODELS = ('model.int8.onnx', 'tokens.txt', 'silero_vad.onnx')


def _runtime():
    # Never use the track, a project setting or PATH to choose an interpreter.
    import pwd
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / 'Library/Application Support/Soundfolio/runtime'


def _interpreter():
    root = _runtime()
    python = root / '.venv/bin/python'
    if root.resolve(strict=True) != root or not os.access(python, os.X_OK):
        return None
    files = (python.resolve(strict=True), *(root / 'models' / name for name in MODELS))
    for path in (root, root / '.venv', python.parent, root / 'models', *files):
        info = path.lstat()
        if (info.st_uid not in (0, os.getuid()) or info.st_mode & 0o022
                or getattr(info, 'st_flags', 0) & 0x40000000):
            return None
        if path in files:
            if not stat.S_ISREG(info.st_mode) or not info.st_size:
                return None
        elif not stat.S_ISDIR(info.st_mode):
            return None
    return str(python)


def _run(argv, timeout, cancelled, data=None):
    if cancelled():
        return None
    with subprocess.Popen(argv, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd='/',
                          env={'PATH': '/usr/bin:/bin', 'LC_CTYPE': 'UTF-8',
                               'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'}) as proc:
        deadline = time.monotonic() + timeout
        try:
            while not cancelled() and time.monotonic() < deadline:
                try:
                    output, _ = proc.communicate(input=data, timeout=.2)
                    return output if proc.returncode == 0 and not cancelled() else None
                except subprocess.TimeoutExpired:
                    # communicate resumes the same buffered input on retries.
                    data = None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    return None


def _plausible(text, duration):
    han = ''.join(HAN.findall(text))
    if not 3 <= len(han) <= 24 or len(text) > 60 or duration < 480:
        return False
    if len(set(han) - FILLERS) < 3 or len(han) * 1000 > duration * 10:
        return False
    if re.search(r'(.{1,4})\1{2,}|感谢观看|谢谢观看|订阅|字幕组|翻译字幕|点赞关注', han):
        return False
    return len(han) * 2 >= sum(char.isalnum() for char in text)


def _lines(tokens, timestamps, offset, start, end):
    """Split at pauses and punctuation, retaining only model-observed times."""
    if len(tokens) != len(timestamps) or not tokens or len(tokens) > 256:
        return []
    pieces, lines = [], []

    def finish(boundary):
        if not pieces:
            return
        text = ''.join(token for _, token in pieces).replace('▁', ' ').strip(' ，。？！、,.!?')
        begin = max(start, pieces[0][0] - 90)
        stop = min(end, boundary, pieces[-1][0] + 480)
        if _plausible(text, stop - begin):
            lines.append({'startMs': begin, 'endMs': stop, 'text': text})
        pieces.clear()

    for token, seconds in zip(tokens, timestamps):
        stamp = offset + round(seconds * 1000)
        if stamp < start or stamp >= end or not token or '<' in token or '>' in token:
            continue
        if not any(char.isalnum() for char in token):
            if token in '，。？！；,.!?;' and len(pieces) >= 3:
                finish(stamp + 250)
            continue
        if pieces and (stamp - pieces[-1][0] > 940 or stamp - pieces[0][0] > 5200
                       or len(pieces) >= 18):
            finish(stamp - 90)
        pieces.append((stamp, token))
    finish(end)
    return lines


def _recognize(data):
    import numpy as np
    import sherpa_onnx as sherpa

    samples = np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768
    root = _runtime() / 'models'
    config = sherpa.VadModelConfig()
    config.silero_vad.model = str(root / MODELS[2])
    # Singing under a backing track can score below a spoken-word detector's
    # default. Admit candidates here, then require diverse Mandarin evidence.
    config.silero_vad.threshold = .25
    config.silero_vad.min_silence_duration = .4
    config.silero_vad.min_speech_duration = .45
    config.silero_vad.max_speech_duration = WINDOW_SECONDS
    detector = sherpa.VoiceActivityDetector(config, buffer_size_in_seconds=32)
    recognizer = sherpa.OfflineRecognizer.from_sense_voice(
        model=str(root / MODELS[0]), tokens=str(root / MODELS[1]), language='zh',
        sample_rate=RATE, num_threads=3, use_itn=True)
    rows = []
    for pos in range(0, len(samples), 512):
        detector.accept_waveform(samples[pos:pos + 512])
        if pos + 512 >= len(samples):
            detector.flush()
        while not detector.empty():
            span = detector.front
            left, right = span.start, min(len(samples), span.start + len(span.samples))
            detector.pop()
            # Long, continuous backing tracks can keep VAD open. Bound each
            # decode and give both edges context without duplicating tokens.
            count = max(1, math.ceil((right - left) / (WINDOW_SECONDS * RATE)))
            for i in range(count):
                start = left + (right - left) * i // count
                end = left + (right - left) * (i + 1) // count
                offset = max(0, start - RATE // 3)
                stream = recognizer.create_stream()
                stream.accept_waveform(RATE, samples[offset:end + RATE // 3])
                recognizer.decode_stream(stream)
                result = stream.result
                if result.lang not in ('zh', '<|zh|>'):
                    continue
                rows.extend(_lines(result.tokens, result.timestamps,
                                   offset * 1000 // RATE, start * 1000 // RATE, end * 1000 // RATE))
    return rows


def _timeline(track, rows, decoded_ms):
    from app.storage import validate_timeline
    duration = track.get('durationMs') or track.get('audioClockDurationMs') or decoded_ms
    if (not math.isfinite(duration) or abs(duration - decoded_ms) > 20 or not rows
            or not isinstance(rows, list) or len(rows) > 1000):
        return None
    segments, previous_end = [], 0
    for row in rows:
        start, end = max(previous_end, row['startMs']), min(row['endMs'], duration)
        if _plausible(row['text'], end - start):
            segments.append({'startMs': start, 'endMs': end, 'text': row['text']})
            previous_end = end
    unique = {row['text'] for row in segments}
    counts = [len(HAN.findall(text)) for text in unique]
    if (len(unique) < 3 or sum(counts) < 18 or sum(count >= 5 for count in counts) < 2
            or sum(s['endMs'] - s['startMs'] for s in segments) < duration * .06):
        return None
    timeline = {'schemaVersion': 1, 'versionId': track['versionId'], 'durationMs': duration,
                'quality': 'sentence', 'provider': 'local-sensevoice',
                'timingProvenance': 'local_asr_sentence', 'acousticAccuracyVerified': False,
                'segments': segments}
    return validate_timeline(timeline, track['versionId'], duration)


def transcribe(track: dict, *, cancelled=None) -> dict | None:
    """Recognize a verified local file, returning no draft on failure or cancellation."""
    from app.lyric_cache import VERSION_RE
    from app.serato_adapter import proof_is_current
    from app.storage import AUDIO_EXTENSIONS
    from worker.studio_render import find_ffmpeg

    cancelled = cancelled or (lambda: False)
    try:
        if cancelled() or not isinstance(track, dict) or not VERSION_RE.fullmatch(track.get('versionId', '')):
            return None
        path = Path(track['path'])
        if (not path.is_absolute() or path.suffix.lower() not in AUDIO_EXTENSIONS or not path.is_file()
                or path.is_symlink() or getattr(path.stat(), 'st_flags', 0) & 0x40000000
                or not proof_is_current(track, str(path))):
            return None
        python = _interpreter()
        ffmpeg = find_ffmpeg() if python else None
        if not ffmpeg:
            return None
        data = _run([ffmpeg, '-nostdin', '-loglevel', 'error', '-xerror',
                     '-protocol_whitelist', 'file', '-format_whitelist', 'aiff,flac,mov,mp3,ogg,wav',
                     '-i', str(path), '-map', '0:a:0', '-ac', '1', '-ar', str(RATE),
                     '-t', str(MAX_SECONDS + 1), '-f', 's16le', 'pipe:1'], 25, cancelled)
        if not data or len(data) % 2 or len(data) > MAX_SECONDS * RATE * 2:
            return None
        output = _run([python, '-I', '-B', str(Path(__file__).resolve()), str(os.getpid())],
                      90, cancelled, data)
        if (not output or len(output) > 500_000 or cancelled()
                or not proof_is_current(track, str(path))):
            return None
        return _timeline(track, json.loads(output), len(data) * 500 / RATE)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, OverflowError,
            subprocess.SubprocessError, ImportError):
        return None


def _watch_parent(pid):
    # The live worker may itself be force-stopped when a deck changes.
    while os.getppid() == pid:
        time.sleep(.25)
    os._exit(1)


if __name__ == '__main__':
    parent = int(sys.argv[1])
    if os.getppid() != parent:
        sys.exit(1)
    threading.Thread(target=_watch_parent, args=(parent,), daemon=True).start()
    data = sys.stdin.buffer.read(MAX_SECONDS * RATE * 2 + 1)
    if not data or len(data) > MAX_SECONDS * RATE * 2 or len(data) % 2:
        sys.exit(1)
    print(json.dumps(_recognize(data), ensure_ascii=False))

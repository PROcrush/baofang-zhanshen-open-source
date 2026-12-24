"""Discover existing, timed local lyrics for one freshly indexed audio version."""
import math
import os
import re
import sqlite3
import stat
import tempfile
import unicodedata
from contextlib import closing
from pathlib import Path

from tinytag import TinyTag, TinyTagException
from tinytag.tinytag import _ID3

from app.local_subtitles import load_local_timeline
from app.lyric_cache import MAX_CACHE_BYTES, encode_json
from app.serato_adapter import proof_is_current
from app.storage import AUDIO_EXTENSIONS


class _TimedID3(_ID3):
    """TinyTag 2.3.2 normally truncates SYLT to hundredths in its LRC output."""

    @staticmethod
    def _lrc_timestamp(seconds):
        minutes, remainder = divmod(round(seconds * 1000), 60_000)
        return f'{minutes:02d}:{remainder // 1000:02d}.{remainder % 1000:03d}'

    def _parse_synced_lyrics(self, content):
        # Do not interpret MPEG frame counts or synced event notes as lyrics.
        if len(content) < 7 or content[4] != 2 or content[5] not in (0, 1):
            return ''
        return super()._parse_synced_lyrics(content)


def _name(text):
    return unicodedata.normalize('NFC', text).casefold()


def _local_file(path):
    info = path.lstat()
    # macOS SF_DATALESS marks a file-provider placeholder. Opening it could
    # initiate a download or stall the worker in the middle of a performance.
    return stat.S_ISREG(info.st_mode) and not getattr(info, 'st_flags', 0) & 0x40000000


def _sidecars(audio):
    # A.lrc cannot choose between A.mp3 and A.wav. A.wav.lrc is unambiguous
    # unless a separate track such as A.wav.flac also owns that stem.
    names = {_name(audio.name), _name(audio.stem)}
    candidates, ambiguous = [], set()
    with os.scandir(audio.parent) as entries:
        for entry in entries:
            stem, suffix = os.path.splitext(entry.name)
            if suffix.lower() in AUDIO_EXTENSIONS and entry.name != audio.name:
                ambiguous.update(names.intersection((_name(stem), _name(entry.name))))
            elif suffix.lower() in ('.lrc', '.srt') and _name(stem) in names:
                candidates.append((_name(stem), Path(entry.path)))
    return [path for key, path in candidates if key not in ambiguous]


def _inbox(runtime, audio, track):
    folder = runtime / 'lyrics-inbox'
    if track.get('ambiguousFilename') or folder.is_symlink() or not folder.is_dir():
        return []
    filename = _name(audio.name)
    matches = [item for item in folder.iterdir()
               if item.suffix.lower() in ('.lrc', '.srt') and _name(item.stem) == filename]
    index = runtime / 'index.sqlite'
    if matches and index.exists():
        # Only inspect the existing path bindings. Do not create or migrate
        # the library in a background lookup process.
        if not _local_file(index):
            return []
        with closing(sqlite3.connect(index.absolute().as_uri() + '?mode=ro', uri=True, timeout=0.1)) as db:
            rows = db.execute('SELECT path FROM bindings WHERE version_id <> ?', (track['versionId'],))
            if any(_name(Path(path).name) == filename for path, in rows):
                return []
    return matches


def _embedded(tag):
    # TinyTag exposes ID3 USLT, millisecond SYLT (as LRC), MP4 and Vorbis
    # lyric fields here. Untimed lyrics do not get an estimated timeline.
    lyrics = tag.other.get('lyrics', []) if tag is not None else []
    if not lyrics:
        return
    with tempfile.TemporaryDirectory(prefix='baofang-lyrics-') as tmp:
        for value in lyrics:
            if not isinstance(value, str) or len(value) > MAX_CACHE_BYTES:
                continue
            if re.search(r'(?m)^\s*\[\d{1,4}:\d\d', value):
                suffix = '.lrc'
            elif '-->' in value:
                suffix = '.srt'
            else:
                continue
            path = Path(tmp) / ('embedded' + suffix)
            path.write_text(value, encoding='utf-8')
            yield path


def _usable_text(text):
    return (not re.search(r'[\x7f-\x9f\ufffd]', text)
            and any(char.isprintable() and not char.isspace() for char in text))


def find_local_timeline(track: dict, runtime: Path) -> dict | None:
    """Return an imported timeline or None. Never change the library or audio.

    Prefer adjacent subtitles, then timed tags, then the full-filename inbox.
    Different usable timelines at the same priority require manual selection.
    The caller can flag a same-name deck collision with ambiguousFilename.
    """
    try:
        audio = Path(track['path'])
        if (track.get('isDemo') or audio.suffix.lower() not in AUDIO_EXTENSIONS
                or not _local_file(audio) or not proof_is_current(track, audio)):
            return None
        duration = track.get('durationMs')
        if duration is None:
            duration = track.get('audioClockDurationMs')
        try:
            reader = _TimedID3 if audio.suffix.lower() == '.mp3' else TinyTag
            tag = reader.get(str(audio), image=False, tags=True, duration=duration is None)
        except (TinyTagException, OSError, ValueError):
            tag = None
        if duration is None and tag and tag.duration:
            duration = tag.duration * 1000
        # Supplying a known clock also prevents the subtitle loader falling
        # back to an external media probe for an unknown or damaged file.
        if (isinstance(duration, bool) or not isinstance(duration, (int, float))
                or not math.isfinite(duration) or not 0 < duration <= 86_400_000):
            return None
        source = dict(track, durationMs=duration)
        for provider, paths in (
                ('local-sidecar', lambda: _sidecars(audio)),
                ('local-embedded', lambda: _embedded(tag)),
                ('local-inbox', lambda: _inbox(Path(runtime), audio, source))):
            found = None
            for path in paths():
                try:
                    if not _local_file(path):
                        continue
                    payload = load_local_timeline(path, source)
                    if not all(_usable_text(row['text']) for row in payload['segments']):
                        continue
                    payload['provider'] = provider
                    encode_json(payload)  # keep the fully expanded timeline within the cache limit
                except (OSError, ValueError, OverflowError):
                    continue
                if found is not None and found != payload:
                    return None
                found = payload
            if found is not None:
                return found if proof_is_current(track, audio) else None
    except (OSError, ValueError, TypeError, KeyError, OverflowError, sqlite3.Error):
        return None
    return None

"""Prepare one Serato file. Audio and timing always stay on the DJ's Mac."""
import json
import re
import sys
import threading
from pathlib import Path

from tinytag import TinyTag, TinyTagException

from app.lyric_cache import encode_json, portable_timeline, read_bytes
from app.serato_adapter import proof_is_current
from app.storage import validate_timeline
from worker.auto_correct import correct_timeline
from worker.local_lyric_sources import find_local_timeline
from worker.lyric_reference import guess_title, normalized, plain_lines, search


def song_tags(track):
    """Only expose a short song title and artist to text search, never a path."""
    path = Path(track['path'])
    try:
        meta = TinyTag.get(str(path), duration=False, image=False)
        title, artist = meta.title or '', meta.artist or ''
    except (OSError, ValueError, TinyTagException):
        title = artist = ''
    title = title or path.stem
    if not isinstance(title, str) or not isinstance(artist, str):
        return '', ''
    if re.search(r'[/\\@:#?=\x00-\x1f]|\d{7}', title + artist):
        return '', ''
    title = re.sub(r'^\s*\d{1,3}[ .、_-]+', '', title)
    parts = re.split(r'\s+[-–—]\s+|(?<=[\u3400-\u9fff])-(?=[\u3400-\u9fff])', title, maxsplit=1)
    if len(parts) == 2 and (not artist or normalized(artist) == normalized(parts[0])):
        artist, title = parts
    title = guess_title(title)
    title = re.sub(r'(?<=[\u3400-\u9fff])\s*[-_ ]?[A-Za-z]{2,12}\s+20\d\d$', '', title)
    title = re.sub(r'\s+(?:DJ\b|Remix\b|Edit\b|Bootleg\b).*$', '', title, flags=re.I).strip()
    artist = artist.strip()
    if (not re.search(r'[\u3400-\u9fff]', title) or len(title) > 48 or len(artist) > 48
            or re.search(r'录音|语音备忘录|会议纪要|未命名|微信语音', title)):
        return '', ''
    return title, artist


def reference_lines(track, runtime, offline):
    # A local reference takes precedence. Its timestamps, if any, are ignored.
    path = Path(track['path']).with_suffix('.txt')
    try:
        if not path.is_symlink() and path.is_file() and not getattr(path.stat(), 'st_flags', 0) & 0x40000000:
            return [(True, '\n'.join(plain_lines(read_bytes(path, limit=120_000).decode('utf-8-sig'))))]
    except (OSError, ValueError):
        pass
    title, artist = song_tags(track)
    if not title:
        return []
    try:
        found = search(title, artist, Path(runtime) / 'reference-cache', offline=offline)
    except (OSError, ValueError, KeyError, TypeError):
        return []
    result = []
    for row in found['candidates']:
        singers = {normalized(name) for name in re.split(r'[/、,&]', row['artist'])}
        exact = normalized(row['title']) == normalized(title) and (not artist or normalized(artist) in singers)
        result.append((exact, '\n'.join(row['lines'])))
    return result


def select_references(timeline, candidates):
    # A DJ prefix or a remix title can obscure an otherwise clear match.
    # Require independent phrases actually present in this recording.
    heard = {normalized(s['text']) for s in timeline['segments'][:500]}
    heard = {line for line in heard if 5 <= len(line) <= 96}
    chosen = []
    for exact, reference in candidates:
        if reference in chosen or len(reference) > 30_000:
            continue
        if not exact:
            text = normalized(reference)
            anchors = []
            for line in sorted(heard, key=len, reverse=True):
                if line in text and not any(line in other for other in anchors):
                    anchors.append(line)
                if len(anchors) >= 3 and sum(map(len, anchors)) >= 20:
                    break
            else:
                continue
        chosen.append(reference)
    return chosen


def prepare(track, runtime, offline, progress=lambda phase: None):
    if not proof_is_current(track, track['path']):
        return {'phase': 'changed'}
    progress('local')
    base = find_local_timeline(track, runtime)
    # Lookup runs concurrently with local speech recognition. Slow providers
    # must never hold up the local result or the live clock.
    refs = []
    def lookup():
        try:
            refs.extend(reference_lines(track, runtime, offline))
        except Exception:
            # A corrupt tag/provider response must not lose a good local file.
            pass

    thread = threading.Thread(target=lookup, daemon=True)
    thread.start()
    if base is None:
        progress('listening')
        from worker.live_transcribe import transcribe
        base = transcribe(track)
    if not base:
        return {'phase': 'missing'}
    progress('checking')
    thread.join(timeout=0.6 if offline else 2.5)
    selected = select_references(base, list(refs))
    fixed, count = correct_timeline(base, selected)
    result = portable_timeline(fixed)
    if count:
        result['correction']['automaticSearch'] = True
    validate_timeline(result, track['versionId'], track.get('durationMs'))
    encode_json(result)
    if not proof_is_current(track, track['path']):
        return {'phase': 'changed'}
    return {'phase': 'ready', 'timeline': result, 'count': count, 'reference': bool(selected)}


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == '__main__':
    try:
        request = json.loads(sys.stdin.buffer.read(65536))
        emit(prepare(request['track'], Path(request['runtime']), request.get('offline') is not False,
                     lambda phase: emit({'phase': phase})))
    except Exception:
        emit({'phase': 'failed'})

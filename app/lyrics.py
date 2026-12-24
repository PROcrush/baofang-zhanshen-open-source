from itertools import compress
import unicodedata

from app.duet import duet_view, parse_singer
from app.karaoke import lyric_frame, sweep_cursor, token_cursor, traditional_lines


def _english_line(text):
    """Only basic/full-width Latin letters, with optional digits and punctuation.

    Treat singer tags as metadata. Preserve lines without letters, mixed
    scripts, and accented text. This is a script rule, not language detection.
    """
    _, content = parse_singer(text)
    found = False
    for char in unicodedata.normalize('NFC', content):
        if 'A' <= char <= 'Z' or 'a' <= char <= 'z' or 'Ａ' <= char <= 'Ｚ' or 'ａ' <= char <= 'ｚ':
            found = True
        elif char.isalpha():
            return False
    return found


def _visible_row(row, timed):
    """Keep complete non-English lines, preserving the original clock boundaries."""
    text = row['text']
    lines = text.splitlines()
    hidden = [_english_line(line) for line in lines]
    if not any(hidden):
        return row
    retained = [i for i, line in enumerate(lines) if not hidden[i] and line.strip()]
    if not retained:
        return None
    # Keep original separators between retained lines. Use exactly the same
    # mask for word tokens, including a token that crosses a line boundary.
    keep = bytearray(len(text))
    offset = 0
    for i, chunk in enumerate(text.splitlines(keepends=True)):
        if not hidden[i] and lines[i].strip():
            size = len(lines[i]) if i == retained[-1] else len(chunk)
            keep[offset:offset + size] = b'\x01' * size
        offset += len(chunk)
    projected = dict(row, text=''.join(compress(text, keep)))
    if timed:
        tokens, offset = [], 0
        for token in row['words']:
            end = offset + len(token['text'])
            piece = ''.join(compress(token['text'], keep[offset:end]))
            if piece:
                tokens.append(dict(token, text=piece))
            offset = end
        projected['words'] = tokens
    else:
        projected.pop('words', None)
    return projected


def live_lyric_view(timeline, *, hide_english=True, duet=False, cache=None):
    """Prepare live display rows before line wrapping, pre-display and tap sync.

    The optional cache lives with a single deck's validated timeline, so a
    30 Hz projection need only inspect lines once per immutable source version.
    """
    if not timeline:
        return timeline
    source = duet_view(timeline) if duet else timeline
    if not hide_english:
        return source
    if cache is not None and cache.get('displaySource') is source:
        return cache['displayView']
    timed = source['quality'] == 'word'
    segments = [visible for row in source['segments'] if (visible := _visible_row(row, timed)) is not None]
    view = dict(source, segments=segments)
    if cache is not None:
        cache.update(displaySource=source, displayView=view)
    return view


def project_lyrics(timeline, position_ms, *, traditional=False, sweep=False, cache=None):
    """Query original-source milliseconds, including no-lyric gaps."""
    hidden = {'text': '', 'nextText': '', 'progress': 0.0, 'quality': 'unavailable', 'visible': False,
              'countdownMs': 0}
    if not timeline:
        return hidden
    segments = timeline['segments']
    if traditional:
        # The validated display view is immutable. Never cache the clock,
        # current row or cursor, which must follow pause, seek and pitch.
        if cache is not None and cache.get('wrappedSource') is timeline:
            rows = cache['wrappedRows']
        else:
            rows = traditional_lines([dict(row, characters=row.get('words', []) if timeline['quality'] == 'word' else [])
                                      for row in segments])
            if cache is not None:
                cache.update(wrappedSource=timeline, wrappedRows=rows)
        frame = lyric_frame(rows, position_ms, pre_display=True)
        if not frame:
            return hidden
        row, following = frame['current'], frame['following']
        timed_words = token_cursor(row, position_ms) is not None
        cursor = sweep_cursor(row, position_ms)
        progress = (cursor[0] + (cursor[1] - cursor[0]) * cursor[2]) / max(1, len(row['text'])) if cursor else 0.
        return {'text': row['text'], 'nextText': following['text'] if following else '',
                'progress': progress, 'quality': 'word' if timed_words else 'sentence',
                'sweepTiming': 'word' if timed_words else 'sentence',
                'visible': True, 'countdownMs': 0, 'waiting': frame['waiting'], 'karaoke': frame}
    for i, segment in enumerate(segments):
        if segment['startMs'] <= position_ms < segment['endMs']:
            effect_clock = dict(startMs=segment['startMs'], endMs=segment['endMs'], positionMs=position_ms)
            if sweep:
                row = dict(segment, characters=segment.get('words', []) if timeline['quality']=='word' else [])
                cursor = sweep_cursor(row, position_ms)
                timed = token_cursor(row, position_ms) is not None
                return {'text':segment['text'], 'nextText':segments[i+1]['text'] if i+1<len(segments) else '',
                        'progress':(cursor[0]+(cursor[1]-cursor[0])*cursor[2])/max(1,len(segment['text'])),
                        'sweepCursor':list(cursor), 'sweepTiming':'word' if timed else 'sentence',
                        'quality':'word' if timed else 'sentence', 'visible':True, 'countdownMs':0,
                        'effectClock':effect_clock}
            progress = 0.0
            if timeline['quality'] == 'word':
                total = len(segment['text'])
                completed = 0.0
                for word in segment['words']:
                    if position_ms >= word['endMs']:
                        completed += len(word['text'])
                    elif position_ms >= word['startMs']:
                        completed += len(word['text']) * (position_ms - word['startMs']) / (word['endMs'] - word['startMs'])
                progress = completed / total if total else 0.0
            return {'text': segment['text'], 'nextText': segments[i+1]['text'] if i+1 < len(segments) else '',
                    'progress': max(0.0, min(1.0, progress)), 'quality': timeline['quality'], 'visible': True,
                    'countdownMs': 0, 'effectClock': effect_clock}
        if position_ms < segment['startMs']:
            return dict(hidden, nextText=segment['text'], countdownMs=segment['startMs'] - position_ms)
    return hidden

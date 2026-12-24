"""Conservative character fixes using supplied text, never its clock."""
from collections import Counter, defaultdict
from copy import deepcopy

from app.lyric_cache import source_timing_provenance
from app.storage import timeline_needs_review, validate_timeline
from worker.lyric_reference import normalized, plain_lines
from worker.reference_match import _pinyin


def _han(char):
    return '\u3400' <= char <= '\u9fff'


def _context(lines, i, reference, j):
    """Count matching adjacent lines in this occurrence, not elsewhere in a chorus."""
    return sum(1 for step in (-1, 1)
               if 0 <= i + step < len(lines) and 0 <= j + step < len(reference)
               and len(lines[i + step]) >= 4
               and lines[i + step] not in (lines[i], reference[j])
               and lines[i + step] == reference[j + step])


def _alternatives(text, choices):
    # A second plausible spelling (including the original) vetoes the change.
    # Stop on the third difference instead of aligning unrelated verses.
    near = []
    for candidate in choices:
        if candidate == text:
            continue
        differences = []
        for pos, (a, b) in enumerate(zip(text, candidate)):
            if a != b:
                differences.append(pos)
                if len(differences) > 2:
                    break
        if len(differences) <= 2:
            near.append((candidate, differences))
            if len(near) > 1:
                return None
    if near and len(near[0][1]) == 1:
        return near[0][0], near[0][1][0]


def _suggest(lines, i, choices, counts, references):
    text = lines[i]
    internal = not references
    if not 4 <= len(text) <= 96 or sum(map(_han, text)) < 4:
        return None
    if (internal and counts[text] != 1) or (not internal and text in choices):
        return None
    option = _alternatives(text, choices)
    if not option:
        return None
    target, pos = option
    before, after = text[pos], target[pos]
    if not (_han(before) and _han(after)):
        return None
    # Pronouns may deliberately alternate between verses.
    if any(before in group and after in group for group in ('他她它祂', '你妳', '的地得')):
        return None
    homophone = _pinyin(text) == _pinyin(target)
    anchors = [_context(lines, i, ref, j) for ref, j in choices[target]]
    if internal:
        # Require one isolated outlier and at least two consistent repetitions.
        if (homophone and sum(map(_han, text)) >= 8 and counts[target] >= 2
                and (counts[target] >= 3 or all(anchors))):
            return pos, after
        return None
    # A longer rendition may contain the exact sampled phrase. Other versions
    # can also put a different line between the same two surrounding anchors.
    for ref in references:
        if any(text in line for line in ref):
            return None
        if 0 < i < len(lines) - 1 and any(
                a == lines[i - 1] and b != target and c == lines[i + 1]
                for a, b, c in zip(ref, ref[1:], ref[2:])):
            return None
    if not homophone:
        # A different pronunciation could simply be another version. Only
        # allow familiar glyph confusions with both adjoining lines intact.
        similar = any(before in group and after in group
                      for group in ('己已巳', '末未', '晴睛', '侯候', '菅管', '乌鸟', '土士'))
        return (pos, after) if similar and max(anchors) == 2 and len(text) >= 6 else None
    required = 2 if len(text) < 6 else 1
    if max(anchors) >= required:
        return pos, after
    # A single long isolated line can still provide strong internal context.
    if len(lines) == 1 and sum(map(_han, text)) >= 8 and 0 < pos < len(text) - 1:
        return pos, after


def _asr_phrase(lines, index, versions):
    """ASR chunks can straddle two printed lines. Never extend a fragment."""
    line = lines[index]
    if not 5 <= len(line) <= 48 or not all(map(_han, line)):
        return None
    # Require an adjacent, exact phrase to anchor the same occurrence.
    left = lines[index - 1] if index else ''
    right = lines[index + 1] if index + 1 < len(lines) else ''
    proposals = set()
    support = set()
    anchored = False
    for ref in versions:
        if line in ref:
            return None
        for pos in range(1, len(line) - 1):
            prefix, suffix = line[:pos], line[pos + 1:]
            start = ref.find(prefix)
            while start >= 0:
                end = start + len(line)
                if ref.startswith(suffix, start + pos + 1):
                    after = ref[start + pos]
                    if not _han(after):
                        return None
                    proposals.add((pos, after))
                    if len(proposals) > 1:
                        return None
                    support.add(ref)
                    anchored |= ((len(left) >= 5 and ref.endswith(left, 0, start))
                                 or (len(right) >= 5 and ref.startswith(right, end)))
                start = ref.find(prefix, start + 1)
    if not proposals:
        return None
    pos, after = proposals.pop()
    if any(line[pos] in g and after in g for g in ('他她它祂', '你妳', '的地得')):
        return None
    same_sound = _pinyin(line[pos]) == _pinyin(after)
    # A non-homophone speech substitution needs a much longer exact context.
    if anchored and len(line) >= 8 and (len(line) >= 12 or same_sound):
        return pos, after
    # Shorter segments need agreement across distinct reference texts plus
    # three other unambiguous phrases, and must be homophones.
    if same_sound and len(support) >= 2 and len(support) == len(set(versions)):
        anchors = {s for s in lines if s != line and len(s) >= 6 and all(s in ref for ref in support)}
        if len(anchors) >= 3 and sum(map(len, anchors)) >= 22:
            return pos, after


def _anchored_pair(lines, index, versions):
    """Repair two substitutions in local ASR only, never infer missing words."""
    source = lines[index]
    if not 8 <= len(source) <= 24 or not all(map(_han, source)) or len(set(versions)) < 2:
        return None
    left = lines[index - 1] if index else ''
    right = lines[index + 1] if index + 1 < len(lines) else ''
    if max(len(left), len(right)) < 8:
        return None
    proposals = set()
    for text in versions:
        if source in text:
            return None
        anchors = set()
        # Take exactly the observed length beside an independently heard
        # neighbour. Ignore unrelated occurrences elsewhere in the chorus.
        for adjacent, before in ((left, True), (right, False)):
            if len(adjacent) < 8:
                continue
            pos = text.find(adjacent)
            while pos != -1:
                start = pos + len(adjacent) if before else pos - len(source)
                if start >= 0:
                    phrase = text[start:start + len(source)]
                    if len(phrase) == len(source) and sum(a != b for a, b in zip(source, phrase)) <= 2:
                        anchors.add(phrase)
                pos = text.find(adjacent, pos + 1)
        if len(anchors) != 1:
            return None
        proposals.update(anchors)
    if len(proposals) != 1:
        return None
    proposed = proposals.pop()
    changed = [(i, b) for i, (a, b) in enumerate(zip(source, proposed)) if a != b]
    if len(changed) != 2 or not all(_han(b) for _, b in changed):
        return None
    if any(source[i] in g and b in g for i, b in changed
           for g in ('他她它祂', '你妳', '的地得')):
        return None
    # One or both must be exact homophones, with at least six unchanged
    # characters and eight matching characters on the adjoining phrase.
    if any(_pinyin(source[i]) == _pinyin(b) for i, b in changed):
        return changed


def _replace(segment, text, edits, index, source):
    if 'originalText' in segment or 'correctionProvenance' in segment:
        return None
    raw = segment['text']
    positions = [i for i, c in enumerate(raw) if normalized(c)]
    if len(positions) != len(text) or any(raw[positions[pos]] != text[pos] for pos, _ in edits):
        return None
    letters = list(raw)
    for pos, after in edits:
        letters[positions[pos]] = after
    corrected = ''.join(letters)
    words = segment.get('words', [])
    if segment.get('characters') or not isinstance(words, list):
        return None
    if words and (not all(isinstance(w, dict) and isinstance(w.get('text'), str) for w in words)
                  or ''.join(word['text'] for word in words) != raw):
        return None
    change = dict(segmentIndex=index, originalText=raw, correctedText=corrected,
                  startMs=segment['startMs'], endMs=segment['endMs'], referenceSource=source,
                  timingAction='provider_token_times_retained' if words else 'sentence_times_retained')
    segment['originalText'] = raw
    segment['text'] = corrected
    segment['correctionProvenance'] = change.copy()
    if words:
        change['originalWords'] = deepcopy(words)
        cursor = 0
        for word in words:
            size = len(word['text'])
            word['text'] = corrected[cursor:cursor + size]
            cursor += size
    return change


def correct_timeline(timeline: dict, references: list[str]) -> tuple[dict, int]:
    """Return the original on abstention, otherwise a copy and changed-line count."""
    if (not isinstance(timeline, dict) or not isinstance(timeline.get('versionId'), str) or not timeline['versionId']
            or timeline.get('correction') or not isinstance(references, list) or len(references) > 10):
        return timeline, 0
    try:
        validate_timeline(timeline, timeline['versionId'])
        lines = [normalized(segment['text']) for segment in timeline['segments']]
        if len(lines) > 500 or sum(map(len, lines)) > 30_000:
            return timeline, 0
        texts = [[normalized(line) for line in plain_lines(ref)] for ref in references]
    except (ValueError, TypeError, KeyError, OverflowError):
        return timeline, 0

    internal = not references
    source = 'repeated_lines' if internal else 'reference_text'
    by_size = defaultdict(lambda: defaultdict(list))
    for ref in texts or [lines]:
        for j, line in enumerate(ref):
            by_size[len(line)][line].append((ref, j))
    counts = Counter(lines)
    versions = [''.join(ref) for ref in texts] if timeline.get('provider') == 'local-sensevoice' else []
    changes = []
    result = None
    for i, text in enumerate(lines):
        replacement = _suggest(lines, i, by_size[len(text)], counts, texts)
        if not replacement and versions:
            replacement = _asr_phrase(lines, i, versions)
        edits = [replacement] if replacement else _anchored_pair(lines, i, versions)
        if not edits:
            continue
        if result is None:
            result = deepcopy(timeline)
        change = _replace(result['segments'][i], text, edits, i, source)
        if change:
            changes.append(change)
    if not changes:
        return timeline, 0
    result['correction'] = dict(status='needs_review' if timeline_needs_review(timeline) else 'applied',
                                referenceSource=source, changes=changes, review=[], timingRealigned=False,
                                originalQuality=timeline['quality'],
                                originalTimingProvenance=source_timing_provenance(timeline))
    result['acousticAccuracyVerified'] = False
    return validate_timeline(result, timeline['versionId']), len(changes)

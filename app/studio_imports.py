"""Classify explicitly dropped, local studio files without guessing a song version."""
from pathlib import Path

from PySide6.QtCore import QUrl

from app.studio_tools import MEDIA_EXTENSIONS


def dropped_files(urls, has_audio=False):
    if not 1 <= len(urls) <= 2:
        raise ValueError('每次可拖入一首歌和一份歌词，或单独拖入一个工程')
    choices = {}
    for value in urls:
        url = QUrl(value)
        if (not url.isLocalFile() or url.authority() or url.hasQuery() or url.hasFragment()
                or not Path(url.toLocalFile()).is_absolute()):
            raise ValueError('请从访达拖入本机文件')
        path = Path(url.toLocalFile())
        if not path.is_file():
            raise ValueError('找不到文件，请确认文件已下载到本机')
        suffix = path.suffix.lower()
        if path.name.lower().endswith('.bfstudio.json'):
            kind = 'project'
        elif suffix in MEDIA_EXTENSIONS['audio']:
            kind = 'audio'
        elif suffix in MEDIA_EXTENSIONS['subtitle'] or suffix == '.json':
            kind = 'lyrics'
        else:
            raise ValueError('请选择音频、SRT / LRC / JSON 歌词或 .bfstudio.json 工程')
        if kind in choices:
            raise ValueError('每次只导入一首歌和一份歌词')
        choices[kind] = str(path)
    if has_audio and choices.keys() != {'lyrics'}:
        raise ValueError('请拖入对应的歌词文件。如需换歌，请使用左侧“更换歌曲”')
    if 'project' in choices and len(choices) != 1:
        raise ValueError('请单独拖入工程文件')
    if not has_audio and choices.keys() == {'lyrics'}:
        raise ValueError('请先选择歌曲，也可以把歌曲和歌词一起拖入')
    return choices

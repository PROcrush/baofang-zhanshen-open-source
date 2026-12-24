"""Create an original, portable-in-workspace example through our v3 schema."""
import json
import uuid
import wave
from pathlib import Path


def create_example(root,runtime):
    from PySide6.QtGui import QColor,QImage,QLinearGradient,QPainter
    from app.composition import empty_composition
    from app.studio import DEFAULT_SETTINGS,ENGINE_ID,PROJECT_KIND,PROJECT_VERSION,file_identity
    folder=Path(runtime)/'studio-examples'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    duration,rate=12,16000
    # Silent reference track keeps the lesson safe on a connected sound system.
    audio = folder / '静音示例.wav'
    with wave.open(str(audio), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(bytes(duration * rate * 2))
    background=folder/'示例背景.png'
    frame=QImage(854,480,QImage.Format_RGBA8888)
    painter=QPainter(frame);gradient=QLinearGradient(0,0,854,480)
    gradient.setColorAt(0,QColor('#352d4a'));gradient.setColorAt(1,QColor('#172c34'))
    painter.fillRect(frame.rect(),gradient);painter.end()
    if not frame.save(str(background)):raise ValueError('示例背景生成失败')
    words=['灯光亮起，今晚就从这里开始','让每一句歌词，都有自己的画面','把喜欢的声音，留在这个夜晚','下一首歌，继续属于我们']
    segments=[{'startMs':index*3000+250,'endMs':index*3000+2750,'text':text,'timingQuality':'sentence'} for index,text in enumerate(words)]
    project=folder/'传统 KTV · 静音示例.bfstudio.json'
    payload={'kind':PROJECT_KIND,'version':PROJECT_VERSION,'engineId':ENGINE_ID,'projectId':str(uuid.uuid4()),
        'durationMs':duration*1000,'segments':segments,'settings':dict(DEFAULT_SETTINGS),
        'sources':{'audio':file_identity(audio),'background':file_identity(background),'reference':None},
        'composition':empty_composition(),'outputFormat':'mp4','concertDraft':None}
    project.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    return str(project)

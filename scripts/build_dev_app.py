"""Build a workspace-linked macOS development launcher, not a signed release."""
import plistlib
import shlex
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from app import BUILD_NUMBER, __version__

bundle = root / 'build/包房战神.app/Contents'
(bundle / 'MacOS').mkdir(parents=True, exist_ok=True)
with (bundle / 'Info.plist').open('wb') as handle:
    plistlib.dump({'CFBundleName': '包房战神', 'CFBundleDisplayName': '包房战神',
                  'CFBundleIdentifier': 'local.baofangzhanshen.standalone-development', 'CFBundleVersion': BUILD_NUMBER,
                  'CFBundleShortVersionString': __version__, 'CFBundleExecutable': 'baofang',
                  'CFBundlePackageType': 'APPL', 'NSHighResolutionCapable': True}, handle)
launcher = bundle / 'MacOS/baofang'
launcher.write_text('#!/bin/zsh\nset -e\ncd ' + shlex.quote(str(root)) + '\nexec ' +
                    shlex.quote(str(root / '.venv/bin/python')) + ' -m app.main --studio "$@"\n')
launcher.chmod(0o755)
print(bundle.parent)

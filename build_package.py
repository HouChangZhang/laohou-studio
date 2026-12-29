# SPDX-License-Identifier: GPL-3.0-only
"""Build the local Windows folder edition without bundling speech models."""
# HFET | WarmU.World | source-fingerprint: bb129cbedf1544a79dfd55b4a57ce24d
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | bb129cbedf1544a79dfd55b4a57ce24d"

import argparse
from datetime import datetime
import os
from pathlib import Path
import struct
import subprocess
import sys

from app_identity import APP_NAME


def write_icon(path):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from brand import logo_image

    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not logo_image(size).save(buffer, 'PNG'):
            raise RuntimeError(f'生成 {size} 像素图标失败')
        images.append((size, bytes(data)))
    offset = 6 + 16 * len(images)
    header = bytearray(struct.pack('<HHH', 0, 1, len(images)))
    for size, data in images:
        header.extend(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    path.write_bytes(header + b''.join(data for _, data in images))


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=root / 'builds',
                        help='构建输出父目录，每次构建创建一个新子目录')
    output = parser.parse_args().output.resolve()
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8:
        parser.error('请使用 Windows x64 上的 64 位 Python 3.12。')
    build = output / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    build.mkdir(parents=True)
    icon = build / 'application.ico'
    write_icon(icon)
    command = [sys.executable, '-m', 'PyInstaller', '--onedir', '--windowed', '--noupx',
               '--icon', str(icon), '--name', APP_NAME, '--manifest', str(root / 'app.manifest'),
               '--distpath', str(build / 'dist'), '--workpath', str(build / 'work'),
               '--specpath', str(build), '--collect-all', 'sherpa_onnx', '--collect-all', 'pypinyin']
    for name in ('README.md', 'LICENSE', 'THIRD_PARTY.md'):
        command.extend(['--add-data', f'{root / name}{os.pathsep}.'])
    command.extend(['--add-data', f'{root / "第三方许可"}{os.pathsep}第三方许可', str(root / 'launcher.py')])
    environment = os.environ.copy()
    windows = Path(os.environ['SystemRoot'])
    environment['PATH'] = os.pathsep.join(map(str, (Path(sys.executable).parent, Path(sys.base_prefix),
                                                    Path(sys.base_prefix) / 'DLLs', windows / 'System32', windows)))
    environment['PYTHONUTF8'] = '1'
    environment['PYINSTALLER_CONFIG_DIR'] = str(build / 'cache')
    subprocess.run(command, cwd=root, env=environment, check=True)
    print(build / 'dist' / APP_NAME / (APP_NAME + '.exe'))


if __name__ == '__main__':
    main()

# SPDX-License-Identifier: GPL-3.0-only
"""Entry point with local crash evidence for failures before the main window opens."""
# HFET | WarmU.World | source-fingerprint: 3128ffea289f4dcebc128df95cca5437
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 3128ffea289f4dcebc128df95cca5437"
import os
from pathlib import Path
import sys
import traceback
from app_identity import APP_NAME


def launch():
    try:
        if len(sys.argv) == 3 and sys.argv[1] == '--check-package':
            from package_check import run
            return run(Path(sys.argv[2]))
        from app import main
        return main()
    except Exception:
        text = traceback.format_exc()
        root = Path(os.environ.get('HF_DATA_DIR', Path(sys.executable).resolve().parent / '个人设置'))
        try:
            root.mkdir(parents=True, exist_ok=True)
            path = root / '启动错误.log'
            path.write_text(text, encoding='utf-8')
            message = '软件未能启动。诊断记录已保存到：\n' + str(path)
        except OSError:
            message = '软件未能启动：\n' + text[-1500:]
        if sys.stderr is not None:
            print(text, file=sys.stderr)
        if sys.platform == 'win32' and '--check-package' not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, APP_NAME + ' · 启动提示', 0x10)
        return 1


if __name__ == '__main__':
    raise SystemExit(launch())

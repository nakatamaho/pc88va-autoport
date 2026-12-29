"""scroll の各項目と画面を照合する。"""
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from frame_compare import main

    sys.exit(main(scroll=True))

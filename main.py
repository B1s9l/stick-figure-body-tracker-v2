from argparse import ArgumentParser
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from body_tracker_app.qt_app.runtime import run_qt_body_tracker


def main():
    parser = ArgumentParser()
    parser.add_argument("--replay", action="store_true", help="Open the Qt replay shell")
    parser.add_argument("--log-file", default="", help="Optional log file to preload")
    args = parser.parse_args()

    raise SystemExit(run_qt_body_tracker(replay=args.replay, initial_log_file=args.log_file))


if __name__ == "__main__":
    main()

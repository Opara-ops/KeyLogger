"""Compatibility entry point for the original project path."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from keyboard_session.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main())

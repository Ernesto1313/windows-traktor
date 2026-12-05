"""Entry point for the frozen reel.exe (see auxvj.spec), as exe_entry.py is
for auxvj.exe: PyInstaller runs it as a top-level module."""

import sys

from auxvj.reel.app import main

if __name__ == "__main__":
    sys.exit(main())

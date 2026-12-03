"""Entry point for the frozen Windows build (see auxvj.spec).

PyInstaller runs its entry script as a top-level module, where the relative
imports in auxvj/__main__.py cannot resolve, so the build starts here.
"""

import sys

from auxvj.app import main

if __name__ == "__main__":
    sys.exit(main())

"""Double-click launcher (no console window) and the PyInstaller entry point."""

import sys

from buddy.app import main

if __name__ == "__main__":
    sys.exit(main())

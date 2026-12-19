"""Launcher exe: starts the bundled embeddable Python with uvk5sim.

Unicorn crashes inside a PyInstaller-frozen process on Windows (reproduced in CI), so the
emulator itself runs on a regular embeddable Python next to this exe; only this tiny
launcher is frozen.
"""
import os
import subprocess
import sys


def main():
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    py = os.path.join(base, "python", "python.exe")
    if not os.path.exists(py):
        print("python\\python.exe nicht gefunden neben", base)
        input("Enter zum Beenden")
        return 1
    return subprocess.call([py, "-m", "uvk5sim", *sys.argv[1:]], cwd=base)


if __name__ == "__main__":
    sys.exit(main())

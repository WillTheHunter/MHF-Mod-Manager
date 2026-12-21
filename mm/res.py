"""Where the bundled files live (works from source and from a PyInstaller build)."""
import os, sys
FROZEN = bool(getattr(sys, "frozen", False))
HERE = os.path.dirname(os.path.abspath(__file__))
def bundle_dir():          # read-only resources shipped inside the app (assets)
    return getattr(sys, "_MEIPASS", os.path.dirname(HERE))
def app_dir():             # writable folder next to the exe / next to the script: mods, runtime, settings, core dll
    return os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else os.path.dirname(HERE)
def asset(name): return os.path.join(bundle_dir(), "assets", name)

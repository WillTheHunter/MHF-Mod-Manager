import sys, os
sys.dont_write_bytecode = True                      # never create __pycache__ / .pyc files next to the program (they trigger antivirus alerts)
if not getattr(sys, "frozen", False): sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from mm.app import run
except ImportError as e:
    import ctypes
    msg = "A required Python package is missing:\n%s\n\nRun install_requirements.bat once (needs internet)." % e
    try: ctypes.windll.user32.MessageBoxW(0, msg, "MHF Mod Manager", 0x10)
    except Exception: print(msg)
    sys.exit(1)
if __name__ == "__main__": sys.exit(run(sys.argv))

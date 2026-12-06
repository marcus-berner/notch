import faulthandler
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_crash = open(ROOT / "crash.log", "a", buffering=1)   # hard crashes write a trace here
faulthandler.enable(_crash)
sys.path.insert(0, str(ROOT))
from notch.app import main  # noqa: E402

sys.exit(main())

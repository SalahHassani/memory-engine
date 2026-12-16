import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_synthetic():
    """The stdlib-only synthetic dataset generator from the backend (Alex Beispiel)."""
    path = ROOT / "backend" / "app" / "dataset" / "synthetic.py"
    spec = importlib.util.spec_from_file_location("me_synthetic", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["me_synthetic"] = mod
    spec.loader.exec_module(mod)
    return mod

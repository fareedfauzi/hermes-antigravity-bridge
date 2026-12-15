"""Load agy-direct/__init__.py as a module named agy_direct (the directory name has a hyphen)."""
import importlib.util
import pathlib
import sys

_PATH = pathlib.Path(__file__).resolve().parent.parent / "agy-direct" / "__init__.py"
_spec = importlib.util.spec_from_file_location("agy_direct", _PATH)
agy = importlib.util.module_from_spec(_spec)
sys.modules["agy_direct"] = agy
_spec.loader.exec_module(agy)

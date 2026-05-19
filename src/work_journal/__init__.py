"""work-journal: automated daily activity digest.

Per D-09: __version__ is sourced from installed wheel metadata via
importlib.metadata.version("work-journal"). When running from a source
checkout that is NOT installed (editable or otherwise), fall back to
"0.0.0+local" so imports still succeed.
"""
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _v

try:
    __version__ = _v("work-journal")
except PackageNotFoundError:
    __version__ = "0.0.0+local"

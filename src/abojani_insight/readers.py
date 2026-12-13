from __future__ import annotations

"""Reader registry: map a file suffix to a loader that returns a DataFrame.

This is the extension point for new source formats. Adding a format means
writing a ``read_<fmt>_upload(bytes)`` function and registering its suffix
here — existing readers are never replaced.
"""

from pathlib import Path
from typing import Callable

import pandas as pd

from abojani_insight.utils_csv import read_csv_upload
from abojani_insight.utils_excel import read_xlsx_upload

Reader = Callable[[bytes], pd.DataFrame]

READERS: dict[str, Reader] = {
    ".csv": read_csv_upload,
    ".xlsx": read_xlsx_upload,
}


def reader_for_suffix(suffix: str) -> Reader:
    key = suffix.lower()
    if key not in READERS:
        raise ValueError(
            f"No reader registered for suffix {suffix!r}; known: {sorted(READERS)}"
        )
    return READERS[key]


def read_table(path: str | Path) -> pd.DataFrame:
    """Read a file from disk, dispatching on its extension."""
    path = Path(path)
    return reader_for_suffix(path.suffix)(path.read_bytes())

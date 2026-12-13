from __future__ import annotations

import io

import pandas as pd


def read_xlsx_upload(
    file_bytes: bytes, sheet: int | str = 0, header: int | None = 0
) -> pd.DataFrame:
    """Read an uploaded ``.xlsx`` byte payload into a DataFrame.

    Mirrors :func:`abojani_insight.utils_csv.read_csv_upload`. ``sheet`` selects
    the worksheet (first by default); ``header`` selects the header row, or
    ``None`` to read the raw grid positionally (used by the transposed
    financial-statement parser). Uses openpyxl under the hood; date-styled cells
    arrive as ``Timestamp`` and serial-stored dates as numbers, both of which the
    ingestion layer normalizes via :mod:`abojani_insight.cleaning`.
    """
    buffer = io.BytesIO(file_bytes)
    return pd.read_excel(buffer, sheet_name=sheet, header=header, engine="openpyxl")

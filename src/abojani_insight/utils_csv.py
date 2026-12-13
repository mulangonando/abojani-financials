from __future__ import annotations

import io
from typing import Iterable

import pandas as pd


def read_csv_upload(file_bytes: bytes) -> pd.DataFrame:
    buffer = io.BytesIO(file_bytes)
    return pd.read_csv(buffer)


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [col.strip().lower() for col in df.columns]
    return df


def to_records(df: pd.DataFrame, columns: Iterable[str]) -> list[dict]:
    return df.loc[:, list(columns)].to_dict(orient="records")

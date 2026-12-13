from __future__ import annotations

from abc import ABC, abstractmethod


class FxProvider(ABC):
    @abstractmethod
    def fetch_daily_rates(self) -> list[dict]:
        raise NotImplementedError


class PlaceholderFxProvider(FxProvider):
    def fetch_daily_rates(self) -> list[dict]:
        return []

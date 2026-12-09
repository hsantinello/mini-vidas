"""Relógio da simulação: 1 tick = 1 dia (ano de 360 dias, 12 meses de 30)."""
from __future__ import annotations

from dataclasses import dataclass

from ..config import DAYS_PER_MONTH, DAYS_PER_YEAR

MONTHS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
SEASONS = ["verão", "verão", "outono", "outono", "outono", "inverno",
           "inverno", "inverno", "primavera", "primavera", "primavera", "verão"]


@dataclass
class Clock:
    day: int = 0  # dias desde o início

    def tick(self) -> None:
        self.day += 1

    @property
    def year(self) -> int:
        return self.day // DAYS_PER_YEAR + 1

    @property
    def month(self) -> int:  # 1..12
        return (self.day % DAYS_PER_YEAR) // DAYS_PER_MONTH + 1

    @property
    def day_of_month(self) -> int:
        return self.day % DAYS_PER_MONTH + 1

    @property
    def season(self) -> str:
        return SEASONS[self.month - 1]

    @property
    def is_month_start(self) -> bool:
        return self.day % DAYS_PER_MONTH == 0

    @property
    def is_year_start(self) -> bool:
        return self.day % DAYS_PER_YEAR == 0

    def label(self, day: int | None = None) -> str:
        d = self.day if day is None else day
        y = d // DAYS_PER_YEAR + 1
        m = (d % DAYS_PER_YEAR) // DAYS_PER_MONTH + 1
        dm = d % DAYS_PER_MONTH + 1
        return f"Ano {y}, {dm:02d}/{MONTHS[m - 1]}"

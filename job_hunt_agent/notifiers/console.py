from __future__ import annotations

from ..models import Analysis
from .digest import format_digest


class ConsoleNotifier:
    name = "console"

    def send(self, analyses: list[Analysis]) -> None:
        print(format_digest(analyses))

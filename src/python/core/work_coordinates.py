from __future__ import annotations

from dataclasses import dataclass

POSITION_PRECISION = 3


def round_position(value: float) -> float:
    return round(value, POSITION_PRECISION) or 0.0


@dataclass(frozen=True)
class WorkCoordinates:
    margin_mm: float = 0.0
    flip_y_at_mm: float | None = None

    @classmethod
    def for_sheet(cls, margin_mm: float, height_mm: float | None, y_origin: str) -> WorkCoordinates:
        return cls(margin_mm, height_mm if y_origin == "front" else None)

    def x(self, x_mm: float) -> float:
        return x_mm + self.margin_mm

    def y(self, y_mm: float) -> float:
        shifted = y_mm + self.margin_mm
        return shifted if self.flip_y_at_mm is None else self.flip_y_at_mm - shifted

    def xy(self, point: tuple[float, float]) -> tuple[float, float]:
        return self.x(point[0]), self.y(point[1])

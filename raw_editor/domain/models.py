from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image


@dataclass(frozen=True)
class EditSettings:
    exposure: float = 0.0
    highlight_recovery: float = 0.0
    brightness: float = 1.0
    white_balance: str = "camera"
    temperature: float = 1.0
    tint: float = 1.0
    gamma: float = 1.0
    noise_reduction: str = "off"
    chromatic_aberration_red: float = 1.0
    chromatic_aberration_blue: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    sharpness: float = 1.0

    def with_change(self, **changes: object) -> "EditSettings":
        return replace(self, **changes)


@dataclass(frozen=True)
class PreviewResult:
    input_path: Path
    image: Image.Image
    settings: EditSettings


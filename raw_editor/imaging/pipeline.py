from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from raw_editor.domain.models import EditSettings, PreviewResult


RAWPY_DEFAULT_GAMMA = 2.222
RAWPY_DEFAULT_GAMMA_SLOPE = 4.5


def build_rawpy_postprocess_params(settings: EditSettings, preview: bool = False) -> dict[str, Any]:
    import rawpy

    params: dict[str, Any] = {
        "use_camera_wb": settings.white_balance == "camera",
        "use_auto_wb": settings.white_balance == "auto",
        "half_size": preview,
        "no_auto_bright": False,
        "output_color": rawpy.ColorSpace.sRGB,  # pyright: ignore[reportPrivateImportUsage]
        "output_bps": 8,
    }

    if settings.exposure != 0.0:
        params["exp_shift"] = 2 ** settings.exposure
    if settings.highlight_recovery > 0.0:
        params["exp_preserve_highlights"] = settings.highlight_recovery
    if settings.brightness != 1.0:
        params["bright"] = settings.brightness
    if settings.gamma != 1.0:
        params["gamma"] = (RAWPY_DEFAULT_GAMMA * settings.gamma, RAWPY_DEFAULT_GAMMA_SLOPE)
    if settings.chromatic_aberration_red != 1.0 or settings.chromatic_aberration_blue != 1.0:
        params["chromatic_aberration"] = (
            settings.chromatic_aberration_red,
            settings.chromatic_aberration_blue,
        )

    if settings.noise_reduction == "light":
        params["fbdd_noise_reduction"] = rawpy.FBDDNoiseReductionMode.Light
    elif settings.noise_reduction == "medium":
        params["fbdd_noise_reduction"] = rawpy.FBDDNoiseReductionMode.Full

    return params


def render_preview(input_path: Path, settings: EditSettings, max_size: tuple[int, int]) -> PreviewResult:
    image = render_raw_image(input_path, settings, preview=True)
    image.thumbnail(max_size, Image.Resampling.LANCZOS)
    return PreviewResult(input_path=Path(input_path), image=image, settings=settings)


def render_full_image(input_path: Path, settings: EditSettings) -> Image.Image:
    return render_raw_image(input_path, settings, preview=False)


def render_raw_image(input_path: Path, settings: EditSettings, preview: bool = False) -> Image.Image:
    import rawpy

    with rawpy.imread(str(input_path)) as raw:
        rgb = raw.postprocess(**build_rawpy_postprocess_params(settings, preview=preview))

    image = Image.fromarray(rgb)
    return apply_postprocess_edits(image, settings)


def apply_postprocess_edits(image: Image.Image, settings: EditSettings) -> Image.Image:
    edited = image.convert("RGB")
    edited = apply_white_balance_edits(edited, settings)
    edited = apply_highlight_recovery(edited, settings.highlight_recovery)
    if settings.contrast != 1.0:
        edited = ImageEnhance.Contrast(edited).enhance(settings.contrast)
    if settings.saturation != 1.0:
        edited = ImageEnhance.Color(edited).enhance(settings.saturation)
    edited = apply_noise_reduction(edited, settings.noise_reduction)
    if settings.sharpness != 1.0:
        edited = apply_sharpness(edited, settings.sharpness)
    return edited


def apply_white_balance_edits(image: Image.Image, settings: EditSettings) -> Image.Image:
    if settings.temperature == 1.0 and settings.tint == 1.0:
        return image

    temperature = max(0.25, settings.temperature)
    tint = max(0.25, settings.tint)
    multipliers = np.array(
        [
            temperature,
            1.0 / tint,
            1.0 / temperature,
        ],
        dtype=np.float32,
    )
    multipliers /= multipliers.mean()

    pixels = np.asarray(image, dtype=np.float32)
    adjusted = np.clip(pixels * multipliers, 0, 255).astype(np.uint8)
    return Image.fromarray(adjusted, mode="RGB")


def apply_highlight_recovery(image: Image.Image, amount: float) -> Image.Image:
    if amount <= 0:
        return image

    strength = min(1.0, max(0.0, amount))
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    luminance = (
        pixels[..., 0] * 0.2126
        + pixels[..., 1] * 0.7152
        + pixels[..., 2] * 0.0722
    )
    knee = 0.62
    highlight_mask = luminance > knee
    if not np.any(highlight_mask):
        return image

    compressed_luminance = luminance.copy()
    compressed_luminance[highlight_mask] = knee + (
        luminance[highlight_mask] - knee
    ) * (1.0 - 0.85 * strength)
    scale = np.divide(
        compressed_luminance,
        np.maximum(luminance, 0.001),
        out=np.ones_like(luminance),
        where=luminance > 0,
    )
    recovered = np.clip(pixels * scale[..., None] * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(recovered, mode="RGB")


def apply_noise_reduction(image: Image.Image, mode: str) -> Image.Image:
    if mode == "light":
        return image.filter(ImageFilter.MedianFilter(size=3))
    if mode == "medium":
        smoothed = image.filter(ImageFilter.MedianFilter(size=3)).filter(ImageFilter.GaussianBlur(radius=0.6))
        return Image.blend(image, smoothed, 0.75)
    return image


def apply_sharpness(image: Image.Image, sharpness: float) -> Image.Image:
    if sharpness < 1.0:
        return ImageEnhance.Sharpness(image).enhance(sharpness)

    percent = int(80 + (sharpness - 1.0) * 120)
    radius = 1.0 + max(0.0, sharpness - 1.0) * 0.4
    return image.filter(ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=2))

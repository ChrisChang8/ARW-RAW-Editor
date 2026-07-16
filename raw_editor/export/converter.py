from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
import os
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Callable, Literal
from uuid import uuid4

from raw_editor.domain import EditSettings
from raw_editor.imaging import render_full_image

if TYPE_CHECKING:
    from PIL import Image


ProgressCallback = Callable[["ConversionResult"], None]
ConversionStatus = Literal["converted", "skipped", "failed", "cancelled"]


@dataclass(frozen=True)
class ConversionResult:
    input_path: Path
    output_path: Path | None
    status: ConversionStatus
    error: str | None = None

    @property
    def success(self) -> bool:
        return self.status == "converted"


@dataclass(frozen=True)
class BatchResult:
    total: int
    succeeded: int
    skipped: int
    failed: int
    cancelled: int
    results: tuple[ConversionResult, ...]


def discover_arw_files(path: Path) -> list[Path]:
    """Return ARW files directly in a folder, or the file itself if it is ARW."""
    path = Path(path)

    if path.is_file():
        return [path] if path.suffix.lower() == ".arw" else []

    if not path.is_dir():
        raise FileNotFoundError(path)

    return sorted(
        (entry for entry in path.iterdir() if entry.is_file() and entry.suffix.lower() == ".arw"),
        key=lambda item: item.name.lower(),
    )


def make_output_path(input_path: Path, export_dir: Path) -> Path:
    """Create the normal JPG path for one input file."""
    return Path(export_dir) / f"{Path(input_path).stem}.jpg"


def select_recent_unconverted_arws(inputs: list[Path], export_dir: Path, limit: int) -> list[Path]:
    """Return up to limit newest ARW files whose normal JPG output does not exist."""
    export_dir = Path(export_dir)
    arw_files = [Path(input_path) for input_path in inputs if Path(input_path).suffix.lower() == ".arw"]
    candidates = [
        input_path
        for input_path in arw_files
        if not make_output_path(input_path, export_dir).exists()
    ]

    return sorted(candidates, key=lambda item: (-item.stat().st_mtime, str(item).lower()))[:limit]


def convert_arw_to_jpg(
    input_path: Path,
    output_path: Path,
    quality: int = 100,
    settings: EditSettings | None = None,
) -> Path:
    input_path = Path(input_path)
    output_path = Path(output_path)

    if input_path.suffix.lower() != ".arw":
        raise ValueError(f"Expected an ARW file, received: {input_path}")

    if not input_path.is_file():
        raise FileNotFoundError(input_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image = render_full_image(input_path, settings or EditSettings())
    _save_jpeg_with_fallback(image, output_path, quality=quality)

    return output_path


def convert_batch(
    inputs: list[Path],
    export_dir: Path,
    progress_callback: ProgressCallback | None = None,
    quality: int = 100,
    max_workers: int | None = None,
    cancel_event: Event | None = None,
    skip_existing: bool = True,
    settings_by_path: dict[Path, EditSettings] | None = None,
) -> BatchResult:
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)

    planned_outputs, initial_results = _plan_output_paths(inputs, export_dir, skip_existing=skip_existing)
    worker_count = max_workers or min(4, max(1, (os.cpu_count() or 1) - 1))
    worker_count = min(worker_count, max(1, len(planned_outputs)))
    results: list[ConversionResult] = []

    def run_one(input_path: Path, output_path: Path) -> ConversionResult:
        if cancel_event is not None and cancel_event.is_set():
            return ConversionResult(input_path=input_path, output_path=output_path, status="cancelled")

        try:
            settings = None
            if settings_by_path is not None:
                settings = settings_by_path.get(input_path) or settings_by_path.get(Path(input_path))
            created_path = convert_arw_to_jpg(input_path, output_path, quality=quality, settings=settings)
            return ConversionResult(input_path=input_path, output_path=created_path, status="converted")
        except Exception as exc:  # noqa: BLE001 - batch conversion should continue per file.
            return ConversionResult(
                input_path=input_path,
                output_path=output_path,
                status="failed",
                error=str(exc),
            )

    if not inputs:
        return _build_batch_result([])

    for result in initial_results:
        results.append(result)
        if progress_callback is not None:
            progress_callback(result)

    if not planned_outputs:
        return _build_batch_result(results)

    planned_index = 0
    futures: dict[Future[ConversionResult], tuple[Path, Path]] = {}

    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        while planned_index < len(planned_outputs) and len(futures) < worker_count:
            input_path, output_path = planned_outputs[planned_index]
            futures[executor.submit(run_one, input_path, output_path)] = (input_path, output_path)
            planned_index += 1

        while futures:
            done, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in done:
                futures.pop(future)
                result = future.result()
                results.append(result)
                if progress_callback is not None:
                    progress_callback(result)

            if cancel_event is not None and cancel_event.is_set():
                break

            while planned_index < len(planned_outputs) and len(futures) < worker_count:
                input_path, output_path = planned_outputs[planned_index]
                futures[executor.submit(run_one, input_path, output_path)] = (input_path, output_path)
                planned_index += 1

        for future, (input_path, output_path) in futures.items():
            if future.cancel():
                result = ConversionResult(input_path=input_path, output_path=output_path, status="cancelled")
                results.append(result)
                if progress_callback is not None:
                    progress_callback(result)

        for future, _ in list(futures.items()):
            if not future.cancelled():
                result = future.result()
                results.append(result)
                if progress_callback is not None:
                    progress_callback(result)

    for input_path, output_path in planned_outputs[planned_index:]:
        result = ConversionResult(input_path=input_path, output_path=output_path, status="cancelled")
        results.append(result)
        if progress_callback is not None:
            progress_callback(result)

    return _build_batch_result(results)


def _build_batch_result(results: list[ConversionResult]) -> BatchResult:
    ordered_results = tuple(sorted(results, key=lambda item: str(item.input_path).lower()))
    succeeded = sum(1 for result in ordered_results if result.status == "converted")
    skipped = sum(1 for result in ordered_results if result.status == "skipped")
    cancelled = sum(1 for result in ordered_results if result.status == "cancelled")
    failed = sum(1 for result in ordered_results if result.status == "failed")

    return BatchResult(
        total=len(ordered_results),
        succeeded=succeeded,
        skipped=skipped,
        failed=failed,
        cancelled=cancelled,
        results=ordered_results,
    )


def _plan_output_paths(
    inputs: list[Path],
    export_dir: Path,
    skip_existing: bool = True,
) -> tuple[list[tuple[Path, Path]], list[ConversionResult]]:
    reserved: set[Path] = set()
    planned: list[tuple[Path, Path]] = []
    skipped: list[ConversionResult] = []

    for input_path in inputs:
        output_path = make_output_path(input_path, export_dir)
        if skip_existing and Path(input_path).suffix.lower() == ".arw" and output_path.exists():
            skipped.append(ConversionResult(input_path=Path(input_path), output_path=output_path, status="skipped"))
            continue

        while output_path in reserved:
            output_path = _increment_output_path(output_path)
        reserved.add(output_path)
        planned.append((Path(input_path), output_path))

    return planned, skipped


def _increment_output_path(path: Path) -> Path:
    stem = path.stem
    parent = path.parent

    if "-" in stem and stem.rsplit("-", 1)[1].isdigit():
        base, index_text = stem.rsplit("-", 1)
        return parent / f"{base}-{int(index_text) + 1}{path.suffix}"

    return parent / f"{stem}-1{path.suffix}"


def _save_jpeg_with_fallback(image: Image.Image, output_path: Path, quality: int) -> None:
    temp_path = output_path.with_name(f".{output_path.stem}.{uuid4().hex}.tmp{output_path.suffix}")
    save_attempts = (
        {"quality": quality, "subsampling": 0, "optimize": True, "progressive": True},
        {"quality": quality, "subsampling": 0},
    )
    last_error: Exception | None = None

    for options in save_attempts:
        try:
            image.save(temp_path, format="JPEG", **options)
            os.replace(temp_path, output_path)
            return
        except OSError as exc:
            last_error = exc
            temp_path.unlink(missing_ok=True)

    if last_error is not None:
        raise last_error

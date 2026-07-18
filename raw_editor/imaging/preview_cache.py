from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from queue import PriorityQueue
from threading import Event, Lock, Thread
from typing import Callable, Literal

from PIL import Image

from raw_editor.domain import EditSettings
from raw_editor.domain.models import PreviewResult


PreviewKind = Literal["edited", "original"]
RenderPreview = Callable[[Path, EditSettings, tuple[int, int]], PreviewResult]


@dataclass(frozen=True)
class PreviewCacheKey:
    path: Path
    settings: EditSettings
    max_size: tuple[int, int]
    kind: PreviewKind = "edited"


@dataclass(frozen=True)
class PreviewRenderResult:
    generation: int
    path: Path
    key: PreviewCacheKey
    image: Image.Image | None = None
    error: str | None = None


@dataclass(order=True, frozen=True)
class PreviewJob:
    priority: int
    sequence: int
    generation: int = field(compare=False)
    key: PreviewCacheKey = field(compare=False)


class PreviewMemoryCache:
    def __init__(self, max_items: int = 48) -> None:
        self.max_items = max(1, max_items)
        self._items: OrderedDict[PreviewCacheKey, Image.Image] = OrderedDict()
        self._lock = Lock()

    def get(self, key: PreviewCacheKey) -> Image.Image | None:
        with self._lock:
            image = self._items.get(key)
            if image is None:
                return None
            self._items.move_to_end(key)
            return image.copy()

    def put(self, key: PreviewCacheKey, image: Image.Image) -> None:
        with self._lock:
            self._items[key] = image.copy()
            self._items.move_to_end(key)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)

    def invalidate_path(self, path: Path, kind: PreviewKind | None = None) -> None:
        target = Path(path)
        with self._lock:
            for key in list(self._items):
                if key.path == target and (kind is None or key.kind == kind):
                    self._items.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class PreviewRenderService:
    def __init__(
        self,
        result_queue: object,
        render_preview_func: RenderPreview,
        *,
        max_workers: int = 2,
        cache_items: int = 48,
    ) -> None:
        self.cache = PreviewMemoryCache(cache_items)
        self._result_queue = result_queue
        self._render_preview = render_preview_func
        self._jobs: PriorityQueue[PreviewJob] = PriorityQueue()
        self._pending_priorities: dict[PreviewCacheKey, int] = {}
        self._minimum_generation = 0
        self._sequence = 0
        self._lock = Lock()
        self._stop_event = Event()
        self._workers = [
            Thread(target=self._worker, daemon=True)
            for _ in range(max(1, max_workers))
        ]
        for worker in self._workers:
            worker.start()

    def get(self, key: PreviewCacheKey) -> Image.Image | None:
        return self.cache.get(key)

    def submit(self, key: PreviewCacheKey, generation: int, *, priority: int = 50) -> None:
        if self.get(key) is not None:
            return

        with self._lock:
            pending_priority = self._pending_priorities.get(key)
            if pending_priority is not None and pending_priority <= priority:
                return
            self._sequence += 1
            self._pending_priorities[key] = priority
            job = PreviewJob(priority=priority, sequence=self._sequence, generation=generation, key=key)
        self._jobs.put(job)

    def cancel_generation(self, generation: int) -> None:
        with self._lock:
            if generation >= self._minimum_generation:
                self._minimum_generation = generation + 1

    def cancel_generations_before(self, generation: int) -> None:
        with self._lock:
            self._minimum_generation = max(self._minimum_generation, generation)

    def invalidate_path(self, path: Path, kind: PreviewKind | None = None) -> None:
        self.cache.invalidate_path(path, kind=kind)

    def shutdown(self) -> None:
        self._stop_event.set()
        for _ in self._workers:
            self._jobs.put(PreviewJob(priority=1000, sequence=0, generation=-1, key=_sentinel_key()))

    def _worker(self) -> None:
        while not self._stop_event.is_set():
            job = self._jobs.get()
            if job.generation == -1:
                self._jobs.task_done()
                return

            with self._lock:
                current_priority = self._pending_priorities.get(job.key)
                if current_priority != job.priority:
                    self._jobs.task_done()
                    continue
                self._pending_priorities.pop(job.key, None)
                cancelled = job.generation < self._minimum_generation

            if cancelled or self.cache.get(job.key) is not None:
                self._jobs.task_done()
                continue

            try:
                result = self._render_preview(job.key.path, job.key.settings, job.key.max_size)
                self.cache.put(job.key, result.image)
                self._result_queue.put(
                    PreviewRenderResult(
                        generation=job.generation,
                        path=job.key.path,
                        key=job.key,
                        image=result.image,
                    )
                )
            except Exception as exc:  # noqa: BLE001 - UI should show per-file render errors.
                self._result_queue.put(
                    PreviewRenderResult(
                        generation=job.generation,
                        path=job.key.path,
                        key=job.key,
                        error=str(exc),
                    )
                )
            finally:
                self._jobs.task_done()


def _sentinel_key() -> PreviewCacheKey:
    return PreviewCacheKey(Path(), EditSettings(), (1, 1))


def preview_warm_window(files: list[Path], active_file: Path, *, previous: int = 1, next_count: int = 3) -> list[Path]:
    if active_file not in files:
        return []

    active_index = files.index(active_file)
    paths: list[Path] = []
    start = max(0, active_index - previous)
    stop = min(len(files), active_index + next_count + 1)
    for index in range(start, stop):
        path = files[index]
        if path != active_file:
            paths.append(path)
    return paths

from pathlib import Path
from threading import Event
import os
import tempfile
import unittest
from unittest import mock

from raw_editor.domain import EditSettings
from raw_editor.export import converter
from raw_editor.export.converter import (
    _save_jpeg_with_fallback,
    convert_arw_to_jpg,
    convert_batch,
    discover_arw_files,
    make_output_path,
    select_recent_unconverted_arws,
)


class ConverterTests(unittest.TestCase):
    def test_discover_arw_files_ignores_non_arw_and_subfolders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.ARW").write_bytes(b"raw")
            (root / "b.arw").write_bytes(b"raw")
            (root / "c.jpg").write_bytes(b"jpg")
            nested = root / "nested"
            nested.mkdir()
            (nested / "d.ARW").write_bytes(b"raw")

            files = discover_arw_files(root)

        self.assertEqual([file.name for file in files], ["a.ARW", "b.arw"])

    def test_discover_single_arw_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "photo.ARW"
            path.write_bytes(b"raw")

            files = discover_arw_files(path)

        self.assertEqual(files, [path])

    def test_make_output_path_uses_normal_jpg_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            export_dir = Path(tmp)
            (export_dir / "photo.jpg").write_bytes(b"jpg")
            (export_dir / "photo-1.jpg").write_bytes(b"jpg")

            output_path = make_output_path(Path("photo.ARW"), export_dir)

        self.assertEqual(output_path.name, "photo.jpg")

    def test_select_recent_unconverted_arws_returns_newest_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            oldest = root / "oldest.ARW"
            newest = root / "newest.ARW"
            middle = root / "middle.ARW"
            for path, timestamp in ((oldest, 100), (newest, 300), (middle, 200)):
                path.write_bytes(b"raw")
                os.utime(path, (timestamp, timestamp))

            files = select_recent_unconverted_arws([oldest, newest, middle], root, 2)

        self.assertEqual([file.name for file in files], ["newest.ARW", "middle.ARW"])

    def test_select_recent_unconverted_arws_skips_existing_and_fills_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / "first.ARW"
            second = root / "second.ARW"
            third = root / "third.ARW"
            for path, timestamp in ((first, 300), (second, 200), (third, 100)):
                path.write_bytes(b"raw")
                os.utime(path, (timestamp, timestamp))
            (root / "first.jpg").write_bytes(b"jpg")

            files = select_recent_unconverted_arws([first, second, third], root, 2)

        self.assertEqual([file.name for file in files], ["second.ARW", "third.ARW"])

    def test_select_recent_unconverted_arws_returns_available_when_under_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            converted = root / "converted.ARW"
            remaining = root / "remaining.ARW"
            for path, timestamp in ((converted, 200), (remaining, 100)):
                path.write_bytes(b"raw")
                os.utime(path, (timestamp, timestamp))
            (root / "converted.jpg").write_bytes(b"jpg")

            files = select_recent_unconverted_arws([converted, remaining], root, 5)

        self.assertEqual([file.name for file in files], ["remaining.ARW"])

    def test_select_recent_unconverted_arws_uses_path_tie_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b_file = root / "b.ARW"
            a_file = root / "a.ARW"
            for path in (b_file, a_file):
                path.write_bytes(b"raw")
                os.utime(path, (100, 100))

            files = select_recent_unconverted_arws([b_file, a_file], root, 2)

        self.assertEqual([file.name for file in files], ["a.ARW", "b.ARW"])

    def test_convert_batch_skips_existing_jpg_without_duplicate_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "photo.ARW"
            source.write_bytes(b"raw")
            (root / "photo.jpg").write_bytes(b"jpg")

            result = convert_batch([source], root, max_workers=1)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.succeeded, 0)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.failed, 0)
        self.assertEqual(result.cancelled, 0)
        self.assertEqual(result.results[0].status, "skipped")
        self.assertEqual(result.results[0].output_path, root / "photo.jpg")
        self.assertFalse((root / "photo-1.jpg").exists())

    def test_convert_batch_cancels_before_starting_work(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "photo.ARW"
            source.write_bytes(b"raw")
            cancel_event = Event()
            cancel_event.set()

            result = convert_batch([source], root, max_workers=1, cancel_event=cancel_event)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.succeeded, 0)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(result.failed, 0)
        self.assertEqual(result.cancelled, 1)
        self.assertEqual(result.results[0].status, "cancelled")
        self.assertFalse((root / "photo.jpg").exists())

    def test_convert_batch_records_non_arw_error_without_stopping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_file = root / "not-raw.jpg"
            bad_file.write_bytes(b"jpg")

            result = convert_batch([bad_file], root, max_workers=1)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.succeeded, 0)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(result.failed, 1)
        self.assertEqual(result.cancelled, 0)
        self.assertIn("Expected an ARW file", result.results[0].error or "")

    def test_convert_arw_to_jpg_applies_editor_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "photo.ARW"
            output = Path(tmp) / "photo.jpg"
            source.write_bytes(b"raw")
            settings = EditSettings(exposure=0.5)

            with mock.patch.object(converter, "render_full_image") as render_mock, mock.patch.object(
                converter,
                "_save_jpeg_with_fallback",
            ) as save_mock:
                created_path = convert_arw_to_jpg(source, output, settings=settings)

        self.assertEqual(created_path, output)
        render_mock.assert_called_once_with(source, settings)
        save_mock.assert_called_once()

    def test_convert_batch_passes_per_file_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "photo.ARW"
            source.write_bytes(b"raw")
            settings = EditSettings(exposure=1.0)

            with mock.patch.object(converter, "convert_arw_to_jpg", return_value=root / "photo.jpg") as convert_mock:
                result = convert_batch(
                    [source],
                    root,
                    max_workers=1,
                    settings_by_path={source: settings},
                )

        self.assertEqual(result.succeeded, 1)
        convert_mock.assert_called_once_with(source, root / "photo.jpg", quality=100, settings=settings)

    def test_jpeg_save_falls_back_when_optimized_progressive_save_fails(self) -> None:
        class FakeImage:
            def __init__(self) -> None:
                self.calls: list[dict[str, object]] = []

            def save(self, path: Path, format: str, **options: object) -> None:
                self.calls.append(options)
                if len(self.calls) == 1:
                    raise OSError("broken data stream when writing image file")
                Path(path).write_bytes(b"jpg")

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "photo.jpg"
            fake_image = FakeImage()

            _save_jpeg_with_fallback(fake_image, output_path, quality=100)  # type: ignore[arg-type]
            self.assertTrue(output_path.exists())

        self.assertEqual(len(fake_image.calls), 2)
        self.assertEqual(fake_image.calls[0]["optimize"], True)
        self.assertEqual(fake_image.calls[0]["progressive"], True)
        self.assertNotIn("optimize", fake_image.calls[1])
        self.assertNotIn("progressive", fake_image.calls[1])


if __name__ == "__main__":
    unittest.main()

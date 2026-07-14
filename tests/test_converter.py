from pathlib import Path
import tempfile
import unittest

from converter import convert_batch, discover_arw_files, make_output_path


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

    def test_make_output_path_auto_renames_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            export_dir = Path(tmp)
            (export_dir / "photo.jpg").write_bytes(b"jpg")
            (export_dir / "photo-1.jpg").write_bytes(b"jpg")

            output_path = make_output_path(Path("photo.ARW"), export_dir)

        self.assertEqual(output_path.name, "photo-2.jpg")

    def test_convert_batch_records_non_arw_error_without_stopping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_file = root / "not-raw.jpg"
            bad_file.write_bytes(b"jpg")

            result = convert_batch([bad_file], root, max_workers=1)

        self.assertEqual(result.total, 1)
        self.assertEqual(result.succeeded, 0)
        self.assertEqual(result.failed, 1)
        self.assertIn("Expected an ARW file", result.results[0].error or "")


if __name__ == "__main__":
    unittest.main()

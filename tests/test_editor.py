from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from PIL import Image

from raw_editor.domain import EditHistory, EditSettings
from raw_editor.imaging import apply_postprocess_edits, build_rawpy_postprocess_params
from raw_editor.ui.app_window import RawEditorApp


class EditorTests(unittest.TestCase):
    def test_get_checked_files_returns_only_checked_export_targets(self) -> None:
        first = mock.Mock()
        first.get.return_value = True
        second = mock.Mock()
        second.get.return_value = False
        third = mock.Mock()
        third.get.return_value = True
        app = RawEditorApp.__new__(RawEditorApp)
        app.selected_files = [Path("first.ARW"), Path("second.ARW"), Path("third.ARW")]
        app.file_export_vars = {
            app.selected_files[0]: first,
            app.selected_files[1]: second,
            app.selected_files[2]: third,
        }

        checked = RawEditorApp._get_checked_files(app)

        self.assertEqual(checked, [Path("first.ARW"), Path("third.ARW")])

    def test_edit_settings_defaults_are_neutral(self) -> None:
        settings = EditSettings()

        self.assertEqual(settings.exposure, 0.0)
        self.assertEqual(settings.brightness, 1.0)
        self.assertEqual(settings.white_balance, "camera")
        self.assertEqual(settings.contrast, 1.0)
        self.assertEqual(settings.saturation, 1.0)
        self.assertEqual(settings.sharpness, 1.0)

    def test_rawpy_params_map_exposure_stops_to_multiplier(self) -> None:
        fake_rawpy = SimpleNamespace(
            ColorSpace=SimpleNamespace(sRGB="sRGB"),
            FBDDNoiseReductionMode=SimpleNamespace(Light="light", Full="full"),
        )

        with mock.patch.dict("sys.modules", {"rawpy": fake_rawpy}):
            params = build_rawpy_postprocess_params(
                EditSettings(
                    exposure=1.0,
                    highlight_recovery=0.5,
                    white_balance="custom",
                    temperature=1.2,
                    tint=0.9,
                    noise_reduction="medium",
                ),
                preview=True,
            )

        self.assertEqual(params["exp_shift"], 2.0)
        self.assertEqual(params["exp_preserve_highlights"], 0.5)
        self.assertTrue(params["half_size"])
        self.assertEqual(params["user_wb"], (1.2, 1.0, 0.9, 1.0))
        self.assertEqual(params["fbdd_noise_reduction"], "full")

    def test_edit_history_undo_redo_and_clears_redo_after_new_edit(self) -> None:
        history = EditHistory()
        first = EditSettings(exposure=0.5)
        second = EditSettings(exposure=1.0)

        history.commit(first)
        history.commit(second)

        self.assertEqual(history.undo(), first)
        self.assertTrue(history.can_redo)

        replacement = EditSettings(exposure=-0.5)
        history.commit(replacement)

        self.assertEqual(history.current, replacement)
        self.assertFalse(history.can_redo)
        self.assertEqual(history.undo(), first)

    def test_postprocess_edits_return_rgb_image(self) -> None:
        image = Image.new("RGB", (4, 4), "gray")

        edited = apply_postprocess_edits(
            image,
            EditSettings(contrast=1.2, saturation=0.8, sharpness=1.5),
        )

        self.assertEqual(edited.mode, "RGB")
        self.assertEqual(edited.size, (4, 4))


if __name__ == "__main__":
    unittest.main()

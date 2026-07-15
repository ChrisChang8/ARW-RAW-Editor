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

    def test_default_settings_are_not_copyable(self) -> None:
        app = RawEditorApp.__new__(RawEditorApp)
        app.controls_enabled = True
        app.histories = {Path("first.ARW"): EditHistory()}

        self.assertFalse(RawEditorApp._can_copy_file_settings(app, Path("first.ARW")))

    def test_near_default_float_noise_is_not_copyable(self) -> None:
        app = RawEditorApp.__new__(RawEditorApp)
        app.controls_enabled = True
        app.histories = {Path("first.ARW"): EditHistory(EditSettings(brightness=1.0000000001))}

        self.assertFalse(RawEditorApp._can_copy_file_settings(app, Path("first.ARW")))

    def test_non_default_settings_are_copyable(self) -> None:
        app = RawEditorApp.__new__(RawEditorApp)
        app.controls_enabled = True
        app.histories = {Path("first.ARW"): EditHistory(EditSettings(exposure=0.5))}

        self.assertTrue(RawEditorApp._can_copy_file_settings(app, Path("first.ARW")))

    def test_paste_requires_clipboard_and_excludes_source_file(self) -> None:
        app = RawEditorApp.__new__(RawEditorApp)
        app.controls_enabled = True
        app.clipboard_settings = None
        app.clipboard_source_file = None

        self.assertFalse(RawEditorApp._can_paste_file_settings(app, Path("first.ARW")))

        app.clipboard_settings = EditSettings(exposure=0.5)
        app.clipboard_source_file = Path("first.ARW")

        self.assertFalse(RawEditorApp._can_paste_file_settings(app, Path("first.ARW")))
        self.assertTrue(RawEditorApp._can_paste_file_settings(app, Path("second.ARW")))

    def test_remove_checked_files_updates_list_and_active_file(self) -> None:
        first = mock.Mock()
        first.get.return_value = True
        second = mock.Mock()
        second.get.return_value = False
        third = mock.Mock()
        third.get.return_value = True
        app = RawEditorApp.__new__(RawEditorApp)
        app.selected_files = [Path("first.ARW"), Path("second.ARW"), Path("third.ARW")]
        app.active_file = Path("first.ARW")
        app.histories = {path: EditHistory() for path in app.selected_files}
        app.file_export_vars = {
            app.selected_files[0]: first,
            app.selected_files[1]: second,
            app.selected_files[2]: third,
        }
        app.clipboard_settings = EditSettings(exposure=0.5)
        app.clipboard_source_file = Path("third.ARW")
        app._commit_pending_history = mock.Mock()
        app._populate_file_list = mock.Mock()
        app._select_file = mock.Mock()
        app._write_status = mock.Mock()

        RawEditorApp._remove_checked_files(app)

        self.assertEqual(app.selected_files, [Path("second.ARW")])
        self.assertEqual(set(app.histories), {Path("second.ARW")})
        self.assertEqual(set(app.file_export_vars), {Path("second.ARW")})
        self.assertIsNone(app.clipboard_source_file)
        app._select_file.assert_called_once_with(Path("second.ARW"))

    def test_reset_all_resets_every_loaded_file_and_clears_clipboard(self) -> None:
        app = RawEditorApp.__new__(RawEditorApp)
        app.selected_files = [Path("first.ARW"), Path("second.ARW")]
        app.active_file = Path("first.ARW")
        app.histories = {
            Path("first.ARW"): EditHistory(EditSettings(exposure=0.5)),
            Path("second.ARW"): EditHistory(EditSettings(brightness=1.5)),
        }
        app.clipboard_settings = EditSettings(exposure=0.5)
        app.clipboard_source_file = Path("first.ARW")
        app._commit_pending_history = mock.Mock()
        app._sync_controls_from_settings = mock.Mock()
        app._schedule_preview = mock.Mock()
        app._refresh_actions = mock.Mock()

        RawEditorApp._reset_all(app)

        self.assertEqual(app.histories[Path("first.ARW")].current, EditSettings())
        self.assertEqual(app.histories[Path("second.ARW")].current, EditSettings())
        self.assertIsNone(app.clipboard_settings)
        self.assertIsNone(app.clipboard_source_file)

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
                    white_balance="auto",
                    temperature=1.2,
                    tint=0.9,
                    noise_reduction="medium",
                ),
                preview=True,
            )

        self.assertEqual(params["exp_shift"], 2.0)
        self.assertEqual(params["exp_preserve_highlights"], 0.5)
        self.assertTrue(params["use_auto_wb"])
        self.assertTrue(params["half_size"])
        self.assertNotIn("user_wb", params)
        self.assertEqual(params["fbdd_noise_reduction"], "full")

    def test_neutral_rawpy_params_match_original_converter_tone(self) -> None:
        fake_rawpy = SimpleNamespace(
            ColorSpace=SimpleNamespace(sRGB="sRGB"),
            FBDDNoiseReductionMode=SimpleNamespace(Light="light", Full="full"),
        )

        with mock.patch.dict("sys.modules", {"rawpy": fake_rawpy}):
            params = build_rawpy_postprocess_params(EditSettings(), preview=False)

        self.assertEqual(
            params,
            {
                "use_camera_wb": True,
                "use_auto_wb": False,
                "half_size": False,
                "no_auto_bright": False,
                "output_color": "sRGB",
                "output_bps": 8,
            },
        )

    def test_gamma_slider_adjusts_around_rawpy_default_gamma(self) -> None:
        fake_rawpy = SimpleNamespace(
            ColorSpace=SimpleNamespace(sRGB="sRGB"),
            FBDDNoiseReductionMode=SimpleNamespace(Light="light", Full="full"),
        )

        with mock.patch.dict("sys.modules", {"rawpy": fake_rawpy}):
            params = build_rawpy_postprocess_params(EditSettings(gamma=0.5), preview=False)

        self.assertEqual(params["gamma"], (1.111, 4.5))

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

    def test_temperature_and_tint_visibly_shift_color_channels(self) -> None:
        image = Image.new("RGB", (2, 2), (100, 100, 100))

        edited = apply_postprocess_edits(image, EditSettings(temperature=1.5, tint=1.4))

        red, green, blue = edited.getpixel((0, 0))
        self.assertGreater(red, blue)
        self.assertGreater(red, green)

    def test_highlight_recovery_darkens_bright_pixels(self) -> None:
        image = Image.new("RGB", (2, 2), (245, 245, 245))

        edited = apply_postprocess_edits(image, EditSettings(highlight_recovery=1.0))

        self.assertLess(edited.getpixel((0, 0))[0], 245)

    def test_noise_reduction_smooths_isolated_pixel_noise(self) -> None:
        image = Image.new("RGB", (3, 3), (100, 100, 100))
        image.putpixel((1, 1), (255, 255, 255))

        edited = apply_postprocess_edits(image, EditSettings(noise_reduction="light"))

        self.assertEqual(edited.getpixel((1, 1)), (100, 100, 100))

    def test_sharpness_boost_changes_edge_pixels(self) -> None:
        image = Image.new("RGB", (5, 5), (40, 40, 40))
        for x in range(3, 5):
            for y in range(5):
                image.putpixel((x, y), (180, 180, 180))

        edited = apply_postprocess_edits(image, EditSettings(sharpness=3.0))

        self.assertNotEqual(edited.tobytes(), image.tobytes())

    def test_preview_zoom_clamps_to_supported_range_and_step(self) -> None:
        self.assertEqual(RawEditorApp._clamp_preview_zoom(0.1), 0.25)
        self.assertEqual(RawEditorApp._clamp_preview_zoom(4.8), 4.0)
        self.assertEqual(RawEditorApp._clamp_preview_zoom(1.12), 1.0)
        self.assertEqual(RawEditorApp._clamp_preview_zoom(1.13), 1.25)


if __name__ == "__main__":
    unittest.main()

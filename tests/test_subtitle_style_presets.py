"""
Test Suite for Subtitle Style Presets, Flat No-Shadow Rendering, and Persistent User Preferences.
"""

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

from app.core.edit_project import create_project, EditProject, RenderSettings, SubtitleTrackItem
from app.core.subtitle_processor import (
    SubtitleConfig,
    SubtitlePosition,
    SUBTITLE_STYLE_PRESETS,
    get_subtitle_style_preset,
)
from app.core.user_preferences import UserPreferencesStore
from app.ui.widgets.subtitle_card import SubtitleCardWidget
from app.ui.widgets.subtitle_editor_widget import SubtitleEditorWidget


class TestSubtitleStylePresets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_sub_presets_"))
        self.prefs_file = self.temp_dir / "user_preferences.json"
        self.icons_dir = PROJECT_ROOT / "resources" / "icons"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_black_white_flat_preset_force_style(self):
        cfg = SubtitleConfig.from_preset(
            "black_white_flat",
            font_name="Microsoft YaHei",
            font_size=10,
            position=SubtitlePosition.CENTER,
        )
        style_str = cfg.to_force_style_str()
        self.assertIn("PrimaryColour=&H00000000", style_str)
        self.assertIn("OutlineColour=&H00FFFFFF", style_str)
        self.assertIn("Shadow=0", style_str)
        self.assertIn("Bold=1", style_str)
        self.assertIn("BorderStyle=1", style_str)
        self.assertEqual(cfg.shadow, 0)
        self.assertTrue(cfg.bold)

    def test_02_subtitle_card_persists_selected_preset_across_restarts(self):
        store = UserPreferencesStore(self.prefs_file)
        card1 = SubtitleCardWidget(self.icons_dir, prefs_store=store)

        # Default should be black_white_flat
        self.assertEqual(card1.combo_style.currentData(), "black_white_flat")
        cfg1 = card1.get_subtitle_config()
        self.assertEqual(cfg1.primary_color, "&H00000000")
        self.assertEqual(cfg1.outline_color, "&H00FFFFFF")
        self.assertEqual(cfg1.shadow, 0)
        self.assertTrue(cfg1.bold)

        # User selects yellow_black_flat and tweaks outline width to 3
        idx_yellow = card1.combo_style.findData("yellow_black_flat")
        self.assertNotEqual(idx_yellow, -1)
        card1.combo_style.setCurrentIndex(idx_yellow)
        card1.spin_stroke.setValue(3)
        card1.spin_size.setValue(12)

        # Simulate closing and reopening the app with a fresh widget instance
        card2 = SubtitleCardWidget(self.icons_dir, prefs_store=UserPreferencesStore(self.prefs_file))
        self.assertEqual(card2.combo_style.currentData(), "yellow_black_flat")
        self.assertEqual(card2.spin_stroke.value(), 3)
        self.assertEqual(card2.spin_size.value(), 12)
        self.assertTrue(card2.chk_flat.isChecked())
        self.assertTrue(card2.chk_bold.isChecked())

        cfg2 = card2.get_subtitle_config()
        self.assertEqual(cfg2.primary_color, SUBTITLE_STYLE_PRESETS["yellow_black_flat"].primary_color)
        self.assertEqual(cfg2.outline_width, 3)
        self.assertEqual(cfg2.shadow, 0)

    def test_03_workbench_editor_syncs_project_and_persists_default(self):
        store = UserPreferencesStore(self.prefs_file)
        dummy_audio = self.temp_dir / "a.mp3"
        dummy_audio.write_bytes(b"audio")
        proj = create_project(
            project_name="样式同步测试",
            audio_path=str(dummy_audio),
            audio_duration=10.0,
            srt_path=None,
            video_clips=[],
            render_settings=RenderSettings(font_name="Microsoft YaHei", font_size=10),
            initial_subtitles=[
                SubtitleTrackItem(1, 0.0, 2.0, "金龙王还被封印在神禁之地", "金龙王还被封印在神禁之地")
            ],
        )

        editor = SubtitleEditorWidget(self.icons_dir, prefs_store=store)
        editor.set_project(proj)

        # Switch style in workbench to black_white_flat
        idx = editor.combo_style.findData("black_white_flat")
        editor.combo_style.setCurrentIndex(idx)

        self.assertEqual(proj.render_settings.style_preset, "black_white_flat")
        self.assertEqual(proj.render_settings.primary_color, "&H00000000")
        self.assertEqual(proj.render_settings.outline_color, "&H00FFFFFF")
        self.assertEqual(proj.render_settings.shadow, 0)
        self.assertTrue(proj.render_settings.bold)

        # Save & reload project
        proj_path = self.temp_dir / "test_style.clipforge"
        proj.save(proj_path)
        reloaded = EditProject.load(proj_path)
        self.assertEqual(reloaded.render_settings.style_preset, "black_white_flat")
        self.assertEqual(reloaded.render_settings.shadow, 0)
        self.assertTrue(reloaded.render_settings.bold)
        force_style = reloaded.to_export_options().subtitle_config.to_force_style_str()
        self.assertIn("PrimaryColour=&H00000000", force_style)
        self.assertIn("OutlineColour=&H00FFFFFF", force_style)
        self.assertIn("Shadow=0", force_style)
        self.assertIn("Bold=1", force_style)

        # Verify new main card picks up the persisted style
        card = SubtitleCardWidget(self.icons_dir, prefs_store=UserPreferencesStore(self.prefs_file))
        self.assertEqual(card.combo_style.currentData(), "black_white_flat")

    def test_04_extended_presets_and_custom_colors_persistence(self):
        self.assertGreaterEqual(len(SUBTITLE_STYLE_PRESETS), 10)
        for key, preset in SUBTITLE_STYLE_PRESETS.items():
            cfg = SubtitleConfig.from_preset(key)
            style_str = cfg.to_force_style_str()
            self.assertIn(f"PrimaryColour={preset.primary_color}", style_str)
            self.assertIn(f"OutlineColour={preset.outline_color}", style_str)

        store = UserPreferencesStore(self.prefs_file)
        card1 = SubtitleCardWidget(self.icons_dir, prefs_store=store)
        card1.set_custom_colors(primary_hex="#10B981", outline_hex="#FEF08A")
        self.assertEqual(card1.combo_style.currentData(), "custom")

        # Reopen app -> custom text & outline colors must persist
        card2 = SubtitleCardWidget(self.icons_dir, prefs_store=UserPreferencesStore(self.prefs_file))
        self.assertEqual(card2.combo_style.currentData(), "custom")
        cfg2 = card2.get_subtitle_config()
        self.assertEqual(cfg2.primary_color, "&H0081B910")
        self.assertEqual(cfg2.outline_color, "&H008AF0FE")


if __name__ == "__main__":
    unittest.main()

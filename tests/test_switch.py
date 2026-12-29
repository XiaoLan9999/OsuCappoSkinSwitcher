import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from osucappo import capoo


class SwitchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skin = self.root / "Skins" / capoo.SKIN_FOLDER_NAME
        self.source = self.skin / "_resolutions" / "1920x1080"
        (self.source / "images").mkdir(parents=True)
        (self.source / "images" / "note.png").write_bytes(b"new")
        (self.source / "hit.wav").write_bytes(b"new hit")
        (self.skin / "images").mkdir()
        (self.skin / "images" / "mine.png").write_bytes(b"custom")
        (self.skin / "hit.wav").write_bytes(b"original")
        capoo.config = {"osu_path": str(self.root)}
        dialogs = patch.object(capoo, "messagebox")
        self.dialogs = dialogs.start()
        self.addCleanup(dialogs.stop)

    def assert_originals(self):
        self.assertEqual((self.skin / "images" / "mine.png").read_bytes(), b"custom")
        self.assertFalse((self.skin / "images" / "note.png").exists())
        self.assertEqual((self.skin / "hit.wav").read_bytes(), b"original")
        self.dialogs.showerror.assert_called_once()
        self.dialogs.showinfo.assert_not_called()

    def test_copy_failure_does_not_remove_existing_folder(self):
        with patch.object(capoo.shutil, "copytree", side_effect=OSError("full")):
            capoo.switch_resolution("1920x1080")
        self.assert_originals()

    def test_second_publish_failure_restores_previous_items(self):
        replace = os.replace
        published = []

        def fail_once(src, dst):
            if Path(dst).parent == self.skin:
                published.append(dst)
                if len(published) == 2:
                    raise OSError("busy")
            return replace(src, dst)

        with patch.object(capoo.os, "replace", side_effect=fail_once):
            capoo.switch_resolution("1920x1080")
        self.assert_originals()

    def test_success_keeps_backup_including_custom_files(self):
        capoo.switch_resolution("1920x1080")
        self.dialogs.showinfo.assert_called_once()
        self.assertEqual((self.skin / "images" / "note.png").read_bytes(), b"new")
        self.assertEqual((self.skin / "hit.wav").read_bytes(), b"new hit")
        backup = next((self.skin / "_resolutions" / "_backups").iterdir())
        self.assertEqual((backup / "images" / "mine.png").read_bytes(), b"custom")
        self.assertEqual((backup / "hit.wav").read_bytes(), b"original")

    def test_bad_config_and_session_only_selection(self):
        config_path = self.root / "config.json"
        with patch.object(capoo, "CONFIG_FILE", config_path), \
             patch.object(capoo.filedialog, "askdirectory", return_value=str(self.root)):
            for bad in ("[", "[]", '{"osu_path":5}'):
                config_path.write_text(bad, encoding="utf-8")
                self.assertEqual(capoo.load_config(), {})
            with patch.object(capoo.os, "replace", side_effect=PermissionError("readonly")):
                self.assertEqual(capoo.select_osu_path(), capoo.config)
            self.assertEqual(config_path.read_text(encoding="utf-8"), bad)
            self.assertEqual(capoo.select_osu_path(), capoo.config)
            self.assertEqual(json.loads(config_path.read_text(encoding="utf-8")), capoo.config)
            self.assertIn(bad, [p.read_text(encoding="utf-8") for p in self.root.glob("*.bak")])

    def test_legacy_setting_is_read_without_modification(self):
        legacy = self.root / "config.json"
        legacy.write_text(json.dumps(capoo.config), encoding="utf-8")
        with patch.object(capoo, "CONFIG_FILE", self.root / "new" / "config.json"), \
             patch.object(capoo, "LEGACY_CONFIG", legacy):
            self.assertEqual(capoo.load_config(), capoo.config)
            self.assertEqual(json.loads(legacy.read_text(encoding="utf-8")), capoo.config)

    def test_failed_recovery_keeps_original_and_reports_location(self):
        replace = os.replace

        def block_image_directory(src, dst):
            if Path(dst) == self.skin / "images":
                raise OSError("busy")
            return replace(src, dst)

        with patch.object(capoo.os, "replace", side_effect=block_image_directory):
            capoo.switch_resolution("1920x1080")
        backup = next((self.skin / "_resolutions" / "_backups").iterdir())
        self.assertEqual((backup / "images" / "mine.png").read_bytes(), b"custom")
        self.assertEqual((self.skin / "hit.wav").read_bytes(), b"original")
        self.assertIn(str(backup), self.dialogs.showerror.call_args.args[1])

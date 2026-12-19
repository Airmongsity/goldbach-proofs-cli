"""Atomic replacements in local auth, submission and lease stores."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from goldbach_cli import config


class StateWriteTests(unittest.TestCase):
    def test_windows_rename_contention_does_not_discard_the_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "submission.json"
            config.save(path, {"id": "first"})
            replace = os.replace
            error = PermissionError("transient file lock")
            error.winerror = 5
            attempts = []

            def rename(src, dst):
                self.assertEqual(json.loads(path.read_text()), {"id": "first"})
                attempts.append(src)
                if len(attempts) < 3:
                    raise error
                return replace(src, dst)

            with patch.object(config.os, "replace", rename), patch.object(config.time, "sleep") as pause:
                config.save(path, {"id": "second"})
            self.assertEqual(pause.call_count, 2)
            self.assertEqual(len(set(attempts)), 1)
            self.assertEqual(json.loads(path.read_text()), {"id": "second"})
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_persistent_or_unrelated_errors_keep_the_old_receipt_and_stop(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "submission.json"
            config.save(path, {"id": "confirmed"})
            for code, tries in ((32, 5), (None, 1)):
                error = PermissionError("persistent")
                if code:
                    error.winerror = code
                with patch.object(config.os, "replace", side_effect=error) as rename, patch.object(
                    config.time, "sleep"
                ), self.assertRaises(PermissionError):
                    config.save(path, {"id": "replacement"})
                self.assertEqual(rename.call_count, tries)
                self.assertEqual(json.loads(path.read_text()), {"id": "confirmed"})
                self.assertEqual(list(path.parent.iterdir()), [path])

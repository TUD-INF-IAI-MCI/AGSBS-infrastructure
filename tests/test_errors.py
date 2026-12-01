"""Test error objects."""

import os
import unittest

from MAGSBS import errors
from MAGSBS.common import setup_i18n

setup_i18n()


class TestSubprocessError(unittest.TestCase):
    """Check path handling of subprocess errors."""

    def test_that_path_is_unset_by_default(self):
        """Leave path empty, so callers can attach affected file."""
        error = errors.SubprocessError(["pandoc"], "failed")
        self.assertIsNone(error.path)
        self.assertNotIn("Path:", str(error))
        self.assertNotIn("path", error.to_json())

    def test_that_given_path_is_made_absolute(self):
        """Report given path as absolute path."""
        error = errors.SubprocessError(["pandoc"], "failed", path="k01.md")
        self.assertEqual(error.path, os.path.abspath("k01.md"))
        self.assertIn("Path: " + error.path, str(error))

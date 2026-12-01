"""Test detection of unset values in lecture configuration."""

import os
import tempfile
import unittest

from MAGSBS.quality_assurance.all_formats import ConfigurationValuesAreAllSet

CONFIG = """<?xml version="1.0" encoding="UTF-8"?>
<metadata xmlns:dc="http://purl.org/dc/elements/1.1"
        xmlns:MAGSBS="http://elvis.inf.tu-dresden.de">
  <dc:title>Analysis</dc:title>
  <dc:creator>{creator}</dc:creator>
</metadata>
"""


class TestConfigurationValuesAreAllSet(unittest.TestCase):
    """Check configuration values for unset entries."""

    def run_checker(self, creator):
        """Write configuration with given creator and return checker result."""
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, ".lecture_meta_data.dcxml")
            with open(path, "w", encoding="utf-8") as file:
                file.write(CONFIG.format(creator=creator))
            return ConfigurationValuesAreAllSet().run(path)

    def test_that_unknown_value_is_reported_with_line_number(self):
        """Report value set to 'Unknown' on its line."""
        error = self.run_checker("Unknown")
        self.assertIsNotNone(error)
        self.assertIn("creator", error.message)
        self.assertEqual(error.lineno, 5)

    def test_that_complete_configuration_passes(self):
        """Accept configuration with all values set."""
        self.assertIsNone(self.run_checker("Jane Doe"))

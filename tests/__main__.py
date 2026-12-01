# mock out warning registry
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
import unittest.mock

import MAGSBS

# Running tests will load the built-in MAGSBS localisation support which is not
# available during test runtime. Hence it's better mocked out. For the few rare
# cases where the warning registry is under test, the mock can be added using a
# patch to the test function.
import MAGSBS.common

with unittest.mock.patch("MAGSBS.common.WarningRegistry"):
    MAGSBS.common.setup_i18n()
    import unittest

    sys.argv.append("discover")
    sys.argv.append("tests")
    unittest.TestProgram(module=None)

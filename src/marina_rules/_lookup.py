"""Compatibility import: ``marina_rules._lookup`` is ``marina_rules_core._lookup``."""
import sys

import marina_rules_core._lookup

sys.modules[__name__] = marina_rules_core._lookup

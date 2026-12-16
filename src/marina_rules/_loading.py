"""Compatibility import: ``marina_rules._loading`` is ``marina_rules_core._loading``."""
import sys

import marina_rules_core._loading

sys.modules[__name__] = marina_rules_core._loading

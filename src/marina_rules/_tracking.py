"""Compatibility import: ``marina_rules._tracking`` is ``marina_rules_core._tracking``."""
import sys

import marina_rules_core._tracking

sys.modules[__name__] = marina_rules_core._tracking

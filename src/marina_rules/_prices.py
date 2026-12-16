"""Compatibility import: ``marina_rules._prices`` is ``marina_rules_core._prices``."""
import sys

import marina_rules_core._prices

sys.modules[__name__] = marina_rules_core._prices

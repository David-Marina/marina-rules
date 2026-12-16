"""Compatibility import: ``marina_rules._fees`` is ``marina_rules_core._fees``."""
import sys

import marina_rules_core._fees

sys.modules[__name__] = marina_rules_core._fees

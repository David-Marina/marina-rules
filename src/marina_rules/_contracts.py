"""Compatibility import: ``marina_rules._contracts`` is ``marina_rules_core._contracts``."""
import sys

import marina_rules_core._contracts

sys.modules[__name__] = marina_rules_core._contracts

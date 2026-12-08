"""Compatibility import: ``marina_rules.read`` is ``marina_rules_core.read``."""
import sys

import marina_rules_core.read

sys.modules[__name__] = marina_rules_core.read

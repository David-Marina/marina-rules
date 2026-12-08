"""Forward to the implementation in marina_rules_core."""
import sys
from marina_rules_core import markets as _implementation
sys.modules[__name__] = _implementation

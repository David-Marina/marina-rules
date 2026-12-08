"""``marina_rules.registry`` is ``marina_rules_core.registry``: the same module object (see marina_rules/__init__.py).
``python -m marina_rules.registry`` runs ``python -m marina_rules_core.registry``."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("marina_rules_core.registry", run_name="__main__", alter_sys=True)
else:
    import marina_rules_core.registry
    sys.modules[__name__] = marina_rules_core.registry

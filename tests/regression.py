"""Run a complete original suite against the integrated implementation."""
import argparse
from pathlib import Path
import unittest

SHARED = "attribution audit benchmark investigator lab providers revision".split()
SHIPMENT = "dashboard monitoring phase2b robustness service".split()


def suite(source):
    modules = ["tests.test_" + name for name in SHARED]
    if source == "profiles":
        folder = Path(__file__).parent / "profiles"
        modules += ["tests.profiles." + p.stem for p in sorted(folder.glob("test_*.py"))]
    else:
        modules += ["tests.test_" + name for name in SHIPMENT]
    return unittest.defaultTestLoader.loadTestsFromNames(modules)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("profiles", "shipment"))
    result = unittest.TextTestRunner(verbosity=2).run(suite(parser.parse_args().source))
    raise SystemExit(0 if result.wasSuccessful() else 1)

#!/usr/bin/env python3
"""Identity scratch admission, without generating or exporting any key."""
import importlib.util
from pathlib import Path
import sys
import unittest

spec = importlib.util.spec_from_file_location("alpn_oracle", Path(__file__).with_name("run.py"))
oracle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oracle)


class PrivateIdentityScratch(unittest.TestCase):
    def test_bind_mount_refused_before_creation(self):
        target = Path.cwd() / "identity-scratch-must-not-be-created"
        self.assertFalse(target.exists())
        with self.assertRaisesRegex(RuntimeError, "container-private tmpfs"):
            oracle.require_private_scratch(target)
        self.assertFalse(target.exists())

    def test_private_tmpfs_admitted_without_creating_state(self):
        target = Path("/dev/shm/identity-scratch-not-created")
        self.assertFalse(target.exists())
        oracle.require_private_scratch(target)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PrivateIdentityScratch))
    print(("PASS " if result.wasSuccessful() else "FAIL ") + "alpn-private-identity-scratch", flush=True)
    sys.exit(0 if result.wasSuccessful() else 1)

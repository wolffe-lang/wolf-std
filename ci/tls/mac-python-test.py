"""Check the macOS interpreter guard with simulated host capabilities."""
import io
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest


class MacPython(unittest.TestCase):
    def setUp(self):
        self.target = Path(__file__).with_name('mac-python.py')
        self.assertTrue(self.target.is_file(), 'missing macOS interpreter guard')
        self.publish = runpy.run_path(str(self.target))['publish']
        self.env = io.StringIO()
        self.inputs = dict(path=sys.executable, version=(3, 15, 3), host='darwin', machine='arm64',
                           tls=SimpleNamespace(OPENSSL_VERSION='OpenSSL 4.1.1', HAS_TLSv1_3=True,
                                               HAS_TLSv1_2=True, HAS_ALPN=True))

    def test_exports_only_the_verified_interpreter(self):
        self.publish(self.env, **self.inputs)
        self.assertEqual(self.env.getvalue(), f'PYTHON={sys.executable}\n')

    def test_refuses_missing_tls12(self):
        self.inputs['tls'].HAS_TLSv1_2 = False
        with self.assertRaisesRegex(ValueError, 'HAS_TLSv1_2'):
            self.publish(self.env, **self.inputs)
        self.assertEqual(self.env.getvalue(), '')

    def test_refuses_other_missing_features(self):
        for flag in ('HAS_TLSv1_3', 'HAS_ALPN'):
            with self.subTest(flag=flag):
                tls = SimpleNamespace(**vars(self.inputs['tls']))
                delattr(tls, flag)
                with self.assertRaisesRegex(ValueError, flag):
                    self.publish(self.env, **{**self.inputs, 'tls': tls})
                self.assertEqual(self.env.getvalue(), '')

    def test_refuses_wrong_runtime(self):
        for key, value in [('version', (3, 15, 2)), ('host', 'linux'), ('machine', 'x86_64'),
                           ('path', str(self.target)), ('path', 'python3'), ('path', sys.executable + '\nX=1')]:
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    self.publish(self.env, **{**self.inputs, key: value})
                self.assertEqual(self.env.getvalue(), '')
        self.inputs['tls'].OPENSSL_VERSION = 'LibreSSL'
        with self.assertRaisesRegex(ValueError, 'OpenSSL'):
            self.publish(self.env, **self.inputs)
        self.assertEqual(self.env.getvalue(), '')


if __name__ == '__main__':
    unittest.main()

"""Exercise the native gate without building the subjects or touching a terminal."""
import collections
import contextlib
import io
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock


def load():
    return runpy.run_path(str(Path(__file__).with_name('native-cases.py')))


class PeerPreflight(unittest.TestCase):
    def refusal(self, profile, missing):
        import ssl
        import subprocess
        import sys

        path = Path(__file__).parent / 'tls' / profile / 'peer.py'
        peer = runpy.run_path(str(path))
        flags = {name: name != missing for name in ('HAS_TLSv1_3', 'HAS_TLSv1_2', 'HAS_ALPN')}
        cli = missing != 'openssl-cli>=3'
        version = b'OpenSSL 3.99 fixture\n' if cli else b'LibreSSL 3.9 fixture\n'
        result = subprocess.CompletedProcess([], 0, version, b'')
        out, err = io.StringIO(), io.StringIO()
        # Drive the real version filter on a known existing path without
        # starting any process, creating credentials or opening a socket.
        with (mock.patch.dict(os.environ, TLS_FIXTURE_OPENSSL=sys.executable),
              mock.patch.dict(vars(ssl), flags), mock.patch.object(sys, 'argv', [str(path), sys.executable]),
              mock.patch.object(subprocess, 'run', return_value=result),
              mock.patch.object(os, 'umask', side_effect=AssertionError('preflight was bypassed')),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
            self.assertEqual(peer['main'](), 75)
        self.assertEqual(out.getvalue(), '')
        message = err.getvalue()
        self.assertIn(f'INFRA-NOT-RUN tls-{profile} missing={missing} ', message)
        self.assertIn('python=' + sys.version.split()[0], message)
        self.assertIn('ssl=' + repr(ssl.OPENSSL_VERSION), message)
        self.assertIn('openssl=' + repr(sys.executable if cli else None), message)
        self.assertIn('version=' + repr('OpenSSL 3.99 fixture' if cli else None), message)
        for flag, value in flags.items():
            self.assertIn(f'{flag}={value}', message)

    def test_closure_does_not_require_alpn_or_tls12(self):
        import ssl

        fixture = runpy.run_path(str(Path(__file__).parent / 'tls/fixture.py'))
        tools = fixture['tls_tools']
        found = ('openssl', 'OpenSSL 3.99 fixture')
        err = io.StringIO()
        flags = {'HAS_TLSv1_3': True, 'HAS_TLSv1_2': False, 'HAS_ALPN': False}
        with (mock.patch.dict(vars(ssl), flags),
              mock.patch.dict(tools.__globals__, find_openssl=lambda: found),
              contextlib.redirect_stderr(err)):
            self.assertEqual(tools('tls-closure', ('HAS_TLSv1_3',)), found)
        self.assertEqual(err.getvalue(), '')

    def test_alerts_missing_openssl(self):
        self.refusal('alerts', 'openssl-cli>=3')

    def test_alerts_missing_tls13(self):
        self.refusal('alerts', 'HAS_TLSv1_3')

    def test_alerts_missing_tls12(self):
        self.refusal('alerts', 'HAS_TLSv1_2')

    def test_alerts_missing_alpn(self):
        self.refusal('alerts', 'HAS_ALPN')

    def test_closure_missing_openssl(self):
        self.refusal('closure', 'openssl-cli>=3')

    def test_closure_missing_tls13(self):
        self.refusal('closure', 'HAS_TLSv1_3')

    def child_failure(self, fail_build):
        import subprocess

        gate = load()
        target = ('ci/tls/alerts/main.lu', 'ci/tls/alerts/peer.py')
        failed, blocked = target if fail_build else target[::-1]

        def command(argv, **kwargs):
            if not fail_build and argv[1] == 'build':
                Path(argv[-1]).write_bytes(b'test subject')
                return subprocess.CompletedProcess(argv, 0, '', '')
            return subprocess.CompletedProcess(argv, 75, '', 'missing=HAS_ALPN')

        def run(group):
            if group == target:
                gate['run_group']('wolf', group)

        out, err = io.StringIO(), io.StringIO()
        with (mock.patch.object(subprocess, 'run', side_effect=command),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
            self.assertEqual(gate['dispatch'](gate['PROGRAMS'], 'darwin', run), 1)
        self.assertEqual([l for l in err.getvalue().splitlines() if not l.startswith('BUILT ')],
                         [f"{failed} ValueError((75, '', 'missing=HAS_ALPN'))"])
        self.assertIn(f'FAIL native-case {failed}: observation failed', out.getvalue().splitlines())
        self.assertIn(f'FAIL native-case {blocked}: blocked by {failed}', out.getvalue().splitlines())

    def test_observer_failure_names_observer(self):
        self.child_failure(False)

    def test_build_failure_names_subject(self):
        self.child_failure(True)


class NativeCases(unittest.TestCase):
    def test_exact_registrations(self):
        gate = load()
        paths = gate['PROGRAMS']
        self.assertEqual(len(paths), 14)
        for host in ('linux', 'darwin', 'win32'):
            for omitted in (None, *paths):
                seen = []
                def run(group):
                    seen.append(group)
                capture = io.StringIO()
                with contextlib.redirect_stdout(capture):
                    result = gate['dispatch']([p for p in paths if p != omitted], host, run)
                lines = capture.getvalue().splitlines()
                self.assertEqual(len(lines), 14)
                self.assertEqual(result, int(omitted is not None))
                self.assertEqual([s for s in lines if s.startswith('FAIL ')],
                                 ['FAIL native-case ' + omitted + ': not wired'] if omitted else [])
                for p in paths:
                    if p == omitted:
                        continue
                    if host == 'win32' and p.startswith(('ci/tls/', 'ci/term/')):
                        self.assertTrue(any(s.startswith('SKIP native-case ' + p + ': ') for s in lines))
                    else:
                        self.assertIn('PASS native-case ' + p, lines)
                groups = [g for g in gate['GROUPS'] if any(p != omitted for p in g)]
                if host == 'win32':
                    groups = [g for g in groups if not g[0].startswith(('ci/tls/', 'ci/term/'))]
                self.assertEqual(collections.Counter(seen), collections.Counter(groups))

    def test_public_verification_work(self):
        check = runpy.run_path(str(Path(__file__).parent / 'crypto/p256-public-verify-work.py'))
        rows = check['CASES']
        self.assertEqual((len(rows), sum(r['valid'] for r in rows)), (25, 12))
        good = []
        for case in rows:
            verdict = str(case['valid']).lower()
            units = case['units']
            adds = case['columns'] + 1
            good.append(f"{case['id']} {verdict} {verdict} {units} {units} {adds} 256 0 {3716 + 14 * adds}")
        schedule = ['key-one true true 256 256 256', 'key-n-minus-one true true 256 256 256']
        with self.assertRaises(ValueError):
            check['check']('\n'.join(good))
        for bad in [schedule[:-1], schedule[::-1], schedule + schedule[1:]]:
            with self.assertRaises(ValueError):
                check['check']('\n'.join(good + bad))
        with self.assertRaisesRegex(ValueError, 'p256-key-schedule'):
            check['check']('\n'.join(good + schedule))
        schedule += ['key-rfc6979 true true 256 256 256', 'sign-sample true true 256 256 256']
        for which in range(4):
            for index in range(1, 6):
                bad = schedule.copy()
                fields = bad[which].split()
                fields[index] = 'false' if index < 3 else '255'
                bad[which] = ' '.join(fields)
                with self.assertRaisesRegex(ValueError, 'p256-key-schedule'):
                    check['check']('\n'.join(good + bad))
        good.extend(schedule)
        check['check']('\n'.join(good))
        for bad in [[], good[:-1], good + good[:1], [good[1], *good[1:]]]:
            with self.assertRaises(ValueError):
                check['check']('\n'.join(bad))
        for i, replacement in enumerate(['other', 'false', 'false', '0', '0', '197', '255', '1', '6487']):
            cols = good[0].split()
            self.assertNotEqual(cols[i], replacement)
            cols[i] = replacement
            with self.assertRaises(ValueError):
                check['check']('\n'.join([' '.join(cols), *good[1:]]))

    def test_verification_is_the_only_joint_caller(self):
        gate = runpy.run_path(str(Path(__file__).parent / 'crypto/p256-public-verify-work.py'))
        fixture = ('fn verify_joint() {\n}\n'
                   'pub fn verify() {\n    verify_joint()\n}\n'
                   'fn other() {\n    // verify_joint() is not a call\n}\n')
        guard = gate['check_callers']
        guard(fixture)
        for bad in [fixture.replace('pub fn verify()', 'fn other_site()'),
                    fixture.replace('fn verify_joint', 'pub fn verify_joint'),
                    fixture.replace('    verify_joint()', ''),
                    fixture.replace('    //', '    verify_joint () //'),
                    fixture.replace('    //', '    verify_joint() //')]:
            with self.assertRaisesRegex(ValueError, 'p256-joint-callers'):
                guard(bad)

    def test_joint_caller_in_a_sibling_file(self):
        gate = runpy.run_path(str(Path(__file__).parent / 'crypto/p256-public-verify-work.py'))
        self.assertTrue(callable(gate.get('check_module')))
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp)
            (module / 'p256.lu').write_text('fn verify_joint() {\n}\npub fn verify() {\n    verify_joint()\n}\n')
            other = module / 'other.lu'
            other.write_text('// verify_joint() is only a comment')
            gate['check_module'](module)
            other.write_text('fn other() {\n    verify_joint()\n}\n')
            with self.assertRaisesRegex(ValueError, 'p256-joint-callers'):
                gate['check_module'](module)

    def test_peer_and_terminal_transcripts(self):
        gate = load()
        for name, expected in gate['EXPECTED'].items():
            text = '\n'.join(expected) + '\n'
            gate['transcript'](name, 0, text)
            for rc, bad in ((1, text), (0, ''), (0, text + text), (0, text + 'FAIL extra\n'),
                            (0, text.replace(expected[0], 'SKIP ' + expected[0], 1)), (0, '\n'.join(expected[1:]))):
                with self.assertRaises(ValueError):
                    gate['transcript'](name, rc, bad)

    def test_stream_set_and_memory_controls(self):
        probe = runpy.run_path(str(Path(__file__).parent / 'fs/stream/observe.py'))
        names = {b'x': 0, b'\xff': 3}
        good = ['3 ff', '0 78', 'COUNT 2']
        probe['verify_set'](good, names)
        for bad in [good[1:], good + good, ['0 78', '0 78', 'COUNT 2'],
                    ['0 ff', *good[1:]], ['3 efbfbd', *good[1:]]]:
            with self.assertRaises(ValueError):
                probe['verify_set'](bad, names)
        unit = 1024 * 1024
        probe['check_peak'](unit, 65 * unit, 28 * unit, 32 * unit)
        for bad in [(unit, 2 * unit, unit, unit), (9 * unit, 65 * unit, unit, unit),
                    (unit, 65 * unit, unit, 5 * unit + 1), (unit, 65 * unit, 30 * unit, 32 * unit + 1)]:
            with self.assertRaises(ValueError):
                probe['check_peak'](*bad)

    def test_stream_build_tier_follows_the_host(self):
        import subprocess
        import sys

        gate = load()
        unserved = ('win32', 'freebsd')
        served = ['PASS stream-' + name for name in ('raw', 'vanish', 'deny', 'handles', 'sets', 'rss')]
        for platform in ('linux', 'darwin', 'win32', 'freebsd'):
            builds = []

            def command(argv, **kwargs):
                if argv[1] == 'build':
                    builds.append([str(a) for a in argv])
                    Path(argv[argv.index('-o') + 1]).write_bytes(b'test subject')
                    return subprocess.CompletedProcess(argv, 0, '', '')
                lines = ['PASS stream-unsupported'] if platform in unserved else served
                return subprocess.CompletedProcess(argv, 0, '\n'.join(lines) + '\n', '')

            with (mock.patch.object(sys, 'platform', platform),
                  mock.patch.object(subprocess, 'run', side_effect=command),
                  contextlib.redirect_stderr(io.StringIO())):
                gate['run_group']('wolf', gate['STREAM'])
            # Only hosts that serve the stream have the release tier, and only
            # there is its memory measured; elsewhere the refusal is checked.
            self.assertEqual(len(builds), 1, platform)
            self.assertEqual('--release' in builds[0], platform not in unserved, platform)

    def test_host_name_is_the_system_s(self):
        check = load()['host_name']
        check('linux', 'a.b', 'name [a.b]\n')
        check('darwin', '', 'name []\n')
        check('win32', None, 'row unsupported\n')
        for wrong in (('linux', 'a.b', 'name [a]\n'), ('linux', 'a', 'row io\n'), ('linux', 'a', 'row unsupported\n'),
                      ('linux', 'a', ''), ('win32', None, 'name [a]\n'), ('linux', None, 'row unsupported\n')):
            with self.assertRaises(ValueError):
                check(*wrong)

    def test_env_package_needs_env_alone(self):
        import subprocess

        gate = load()
        refusal = 'error[E1504]: this package uses `std.env` but does not declare the `env` capability'
        cases = (
            # (build with env, build with nothing, the program's output, passes)
            ((0, ''), (2, refusal), 'env alone: true\n', True),
            ((2, 'error[E1504]: does not declare the `exec` capability'), (2, refusal), 'env alone: true\n', False),
            ((0, ''), (0, ''), 'env alone: true\n', False),
            ((0, ''), (2, 'error[E0301]: nothing named'), 'env alone: true\n', False),
            ((0, ''), (2, refusal), 'env alone: false\n', False),
        )
        for declared, bare, output, passes in cases:
            seen = []

            def command(argv, **kwargs):
                if argv[1:2] == ['build']:
                    manifest = (Path(kwargs['cwd']) / 'wolf.pkg').read_text()
                    seen.append('capabilities: [env]' in manifest)
                    code, err = declared if seen[-1] else bare
                    Path(argv[argv.index('-o') + 1]).write_bytes(b'test subject')
                    return subprocess.CompletedProcess(argv, code, '', err)
                return subprocess.CompletedProcess(argv, 0, output, '')

            with (mock.patch.object(subprocess, 'run', side_effect=command),
                  contextlib.redirect_stderr(io.StringIO())):
                if passes:
                    gate['run_group']('wolf', gate['CAPS'])
                    self.assertEqual(seen, [True, False])
                else:
                    with self.assertRaises(ValueError):
                        gate['run_group']('wolf', gate['CAPS'])

    def test_charge_guards(self):
        gate = load()
        for arm in ('ambient', 'noop'):
            charges = [1, 1, 3200000, 1, 8000000, 1, 1, 1] if arm == 'ambient' else [0] * 8
            lines = []
            for r in range(3):
                for i, value in enumerate(charges):
                    lines.append(f'CALL {arm} {r} {i} ok=true charge={value} live=0')
                lines.append(f'ROUND {arm} {r} charge={sum(charges)}')
            text = '\n'.join(lines)
            gate['retention'](arm, 0, text)
            for bad in [text + '\nextra', '', text.replace('ok=true', 'ok=false', 1),
                        text.replace('ROUND ', 'SKIP ', 1), text.replace(' 1 2 ', ' 1 1 ', 1),
                        text.replace('charge=', 'charge=9', 1)]:
                with self.assertRaises(ValueError):
                    gate['retention'](arm, 0, bad)
            if arm == 'ambient':
                for n in (3200000, 8000000):
                    bad = text.replace(str(n), str(n + 1), 1).replace('11200006', '11200007', 1)
                    with self.assertRaises(ValueError):
                        gate['retention'](arm, 0, bad)

    def test_failure_does_not_hide_later_subjects(self):
        gate = load()
        def run(group):
            if group == gate['GROUPS'][0]:
                raise RuntimeError('deliberate child error')
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(gate['dispatch'](gate['PROGRAMS'], 'linux', run), 1)
        self.assertEqual(capture.getvalue().count('PASS native-case '), 13)
        self.assertEqual(capture.getvalue().count('FAIL native-case '), 1)

    def test_sha256_work_guards(self):
        gate = runpy.run_path(str(Path(__file__).parent / 'crypto/sha256-work.py'))
        gate['check_long']('PASS sha256-long\n')
        for bad in ('', 'FAIL sha256-long\n', 'PASS sha256-long\nextra\n'):
            with self.assertRaises(ValueError):
                gate['check_long'](bad)
        self.assertAlmostEqual(gate['check_ir'](60 * 1024 * 1024), 60.0)
        for bad in (0, -1, 71 * 1024 * 1024):
            with self.assertRaises(ValueError):
                gate['check_ir'](bad)


if __name__ == '__main__':
    unittest.main()

"""Exercise the native gate without building the subjects or touching a terminal."""
import collections
import contextlib
import io
from pathlib import Path
import runpy
import tempfile
import unittest


def load():
    return runpy.run_path(str(Path(__file__).with_name('native-cases.py')))


class NativeCases(unittest.TestCase):
    def test_exact_registrations(self):
        gate = load()
        paths = gate['PROGRAMS']
        self.assertEqual(len(paths), 8)
        for host in ('linux', 'darwin', 'win32'):
            for omitted in (None, *paths):
                seen = []
                def run(group):
                    seen.append(group)
                capture = io.StringIO()
                with contextlib.redirect_stdout(capture):
                    result = gate['dispatch']([p for p in paths if p != omitted], host, run)
                lines = capture.getvalue().splitlines()
                self.assertEqual(len(lines), 8)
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
                    groups = [g for g in groups if len(g) == 1]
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
        self.assertEqual(capture.getvalue().count('PASS native-case '), 7)
        self.assertEqual(capture.getvalue().count('FAIL native-case '), 1)


if __name__ == '__main__':
    unittest.main()

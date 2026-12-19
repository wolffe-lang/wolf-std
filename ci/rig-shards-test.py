"""Exercise the real tier verdict with deliberately incomplete matrix evidence."""
import hashlib
import json
import os
import runpy
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'tests/ledger.toml'
PATHS = sorted(p.relative_to(ROOT / 'tests').as_posix() for p in (ROOT / 'tests').rglob('*.lu'))


SHARDS = runpy.run_path(str(ROOT / 'ci/rig-shards.py'))
INDEX = {path: i for i, path in enumerate(PATHS)}
A, B = [[INDEX[p] for p in group] for group in SHARDS['assign'](PATHS, SHARDS['weights']())]


def witness(key, rows):
    # Independent encoding of a runner's observed set.
    digest = hashlib.sha256(LEDGER.read_text(encoding='utf-8').encode()).hexdigest()
    mask = sum(1 << i for i in rows)
    return f'{key}:{digest}:{len(rows)}:{mask:x}'


def judge(change):
    cmd = [sys.executable, '-I', str(ROOT / 'ci/tiers.py')]
    plan = subprocess.run(cmd + ['plan', '--event', 'push', '--json'], cwd=ROOT,
                          check=True, capture_output=True, text=True)
    data = json.loads(plan.stdout)
    outputs = {name: json.dumps(value) for name, value in data['matrix'].items()}
    outputs.update(tier=data['tier'], jobs=json.dumps(data['jobs']))
    a, b = A[:], B[:]
    reports = {host + '_' + number: witness(host + '_' + number, rows)
               for host in ('linux', 'windows') for number, rows in [('1', a), ('2', b)]}
    change(reports, a, b)
    needs = {'plan': {'result': 'success', 'outputs': outputs},
             'rig': {'result': 'success', 'outputs': reports},
             'gates': {'result': 'success', 'outputs': {}}}
    return subprocess.run(cmd + ['verdict'], cwd=ROOT, capture_output=True, text=True,
                          env=dict(os.environ, NEEDS=json.dumps(needs)))


class Coverage(unittest.TestCase):
    def reject(self, change, reason):
        result = judge(change)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(reason, result.stdout + result.stderr)

    def test_complete_pair(self):
        result = judge(lambda r, a, b: None)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count('PASS rig-coverage '), 2)
        self.assertEqual(result.stdout.count(f'union={len(PATHS)} overlap=0'), 2)

    def test_stale_ledger(self):
        self.reject(lambda r, a, b: r.update(linux_1=r['linux_1'].replace(':', ':old', 1)), 'stale ledger')

    def test_swapping_complete_sets_is_not_allowed(self):
        self.reject(lambda r, a, b: r.update(linux_1=witness('linux_1', b), linux_2=witness('linux_2', a)),
                    'assigned shards')

    def test_unknown_inputs_are_not_lost(self):
        self.assertEqual(SHARDS['assign'](['a', 'b', 'c', 'd'], {'unrelated': 50, 'a': 10}),
                         [['a'], ['b', 'c', 'd']])
        with self.assertRaises(ValueError):
            SHARDS['encode']('linux_1', PATHS, 'test', [PATHS[0], PATHS[0]])

    def test_drop(self):
        self.reject(lambda r, a, b: r.update(linux_1=witness('linux_1', a[1:])),
                    'missing=' + PATHS[A[0]])

    def test_overlap(self):
        self.reject(lambda r, a, b: r.update(linux_2=witness('linux_2', b + [a[0]])),
                    'overlap=' + PATHS[A[0]])

    def test_same_total_wrong_union(self):
        self.reject(lambda r, a, b: r.update(linux_2=witness('linux_2', b[1:] + [a[0]])),
                    'missing=' + PATHS[B[0]])

    def test_absent_host_or_shard(self):
        self.reject(lambda r, a, b: r.pop('windows_2'), 'windows_2')

    def test_reports_are_not_interchangeable(self):
        self.reject(lambda r, a, b: r.update(linux_1=r['windows_1']), 'linux_1')

    def test_reject_duplicate_in_one_shard(self):
        self.reject(lambda r, a, b: r.update(windows_1=witness('windows_1', a + [a[0]])),
                    'windows_1')


if __name__ == '__main__':
    unittest.main(verbosity=2)

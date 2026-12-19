"""Exercise the real tier verdict with deliberately incomplete matrix evidence."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'tests/ledger.toml'
PATHS = sorted(p.relative_to(ROOT / 'tests').as_posix() for p in (ROOT / 'tests').rglob('*.lu'))


def witness(key, rows):
    # Independent encoding of a runner's observed set. Use a fixed split
    # here to test set equality without trusting the real load balancer.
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
    a = list(range(0, len(PATHS), 2))
    b = list(range(1, len(PATHS), 2))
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

    def test_drop(self):
        self.reject(lambda r, a, b: r.update(linux_1=witness('linux_1', a[1:])),
                    'missing=' + PATHS[0])

    def test_overlap(self):
        self.reject(lambda r, a, b: r.update(linux_2=witness('linux_2', b + [a[0]])),
                    'overlap=' + PATHS[0])

    def test_same_total_wrong_union(self):
        self.reject(lambda r, a, b: r.update(linux_2=witness('linux_2', b[1:] + [a[0]])),
                    'missing=' + PATHS[1])

    def test_absent_host_or_shard(self):
        self.reject(lambda r, a, b: r.pop('windows_2'), 'windows_2')

    def test_reports_are_not_interchangeable(self):
        self.reject(lambda r, a, b: r.update(linux_1=r['windows_1']), 'linux_1')

    def test_reject_duplicate_in_one_shard(self):
        self.reject(lambda r, a, b: r.update(windows_1=witness('windows_1', a + [a[0]])),
                    'windows_1')


if __name__ == '__main__':
    unittest.main(verbosity=2)

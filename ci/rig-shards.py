"""Assign whole std-test entries and prove actual coverage at tier.

Each runner reports a bit per sorted ledger path plus the count observed
before encoding. Six distinct output names keep the matrix legs separate.
The ledger, not the optional timing hints, is authoritative.
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
HOSTS = {'ubuntu-24.04': 'linux', 'macos-latest': 'macos', 'windows-latest': 'windows'}
PARTS = (1, 2)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inventory():
    text = (ROOT / 'tests/ledger.toml').read_text(encoding='utf-8')
    paths = sorted(re.findall(r'^\[tests\."([^"\n]+\.lu)"\]$', text, re.M))
    actual = sorted(p.relative_to(ROOT / 'tests').as_posix() for p in (ROOT / 'tests').rglob('*.lu'))
    require(len(paths) >= 2 and paths == actual, 'ledger and test paths differ, are duplicated or empty')
    return paths, hashlib.sha256(text.encode()).hexdigest()


def weights():
    out = {}
    for line in (ROOT / 'ci/rig-weights.tsv').read_text(encoding='utf-8').splitlines():
        if line.startswith('#'):
            continue
        value, path = line.split('\t')
        require(path not in out and int(value) > 0, f'bad weight: {line}')
        out[path] = int(value)
    return out


def coverage(paths, first, second):
    for number, part in enumerate((first, second), 1):
        require(part and len(part) == len(set(part)), f'empty or duplicate in shard {number}')
    a, b, ledger = set(first), set(second), set(paths)
    problems = []
    for name, items in [('missing', ledger - (a | b)), ('overlap', a & b), ('extra', (a | b) - ledger)]:
        if items:
            problems.append(name + '=' + ','.join(sorted(items)))
    require(not problems, ' '.join(problems))


def assign(paths, hints):
    groups = [[], []]
    totals = [0, 0]
    for path in sorted(paths, key=lambda p: (-hints.get(p, 1), p)):
        i = min((0, 1), key=lambda j: (totals[j], len(groups[j]), j))
        groups[i].append(path)
        totals[i] += hints.get(path, 1)
    coverage(paths, *groups)
    return [sorted(group) for group in groups]


def encode(key, paths, digest, rows):
    names = set(rows)
    require(names and len(names) == len(rows) and names <= set(paths),
            f'{key}: empty, repeated or unknown observed path')
    mask = sum(1 << i for i, path in enumerate(paths) if path in names)
    return f'{key}:{digest}:{len(rows)}:{mask:x}'


def decode(key, paths, digest, word):
    fields = word.split(':')
    require(len(fields) == 4 and fields[:2] == [key, digest], f'{key}: wrong shard or stale ledger')
    require(fields[2].isdecimal() and re.fullmatch('[0-9a-f]+', fields[3]), f'{key}: malformed report')
    mask = int(fields[3], 16)
    rows = [path for i, path in enumerate(paths) if mask & (1 << i)]
    require(rows and mask.bit_length() <= len(paths) and len(rows) == int(fields[2]),
            f'{key}: bad count, duplicate or out-of-range entry')
    return rows


def verify(legs, outputs):
    # Called by the existing tier verdict, never just by the planner.
    paths, digest = inventory()
    planned = assign(paths, weights())
    hosts = sorted({HOSTS[leg['os']] for leg in legs})
    expected = {f'{host}_{number}' for host in hosts for number in PARTS}
    actual = {k for k, value in outputs.items() if value}
    require(len(expected) == len(legs) and expected == actual,
            f'wrong shard reports: missing={sorted(expected - actual)} extra={sorted(actual - expected)}')
    for host in hosts:
        pair = []
        for number in PARTS:
            key = f'{host}_{number}'
            rows = decode(key, paths, digest, outputs[key])
            pair.append(rows)
        coverage(paths, *pair)
        require(pair == planned, f'{host}: reports do not match the assigned shards')
        print(f'PASS rig-coverage {host} counts={len(pair[0])}+{len(pair[1])} '
              f'union={len(paths)} overlap=0 ledger={digest}')


def cpu_model():
    if sys.platform == 'darwin':
        return subprocess.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'], text=True).strip()
    if sys.platform == 'win32':
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            return winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
    for line in Path('/proc/cpuinfo').read_text(encoding='utf-8').splitlines():
        field, _, value = line.partition(':')
        if field.strip() == 'model name':
            return value.strip()
    raise ValueError('missing CPU model')


def main(action):
    if action == 'cpu':
        model = cpu_model()
        require(model, 'missing CPU model')
        print(f'BEGIN gates host={sys.platform} cpu={model}')
        return
    host = HOSTS[os.environ['RIG_HOST']]
    number = int(os.environ['RIG_PART'])
    require(number in PARTS and host == {'linux': 'linux', 'win32': 'windows', 'darwin': 'macos'}[sys.platform],
            'unexpected host or shard')
    key = f'{host}_{number}'
    target = ROOT / 'target'
    prefix = target / f'std-test-{number}'
    start = prefix.with_suffix('.start')
    observed = prefix.with_suffix('.observed')
    if action == 'begin':
        target.mkdir(exist_ok=True)
        start.write_text(str(time.monotonic_ns()), encoding='ascii')
        observed.unlink(missing_ok=True)
        paths, digest = inventory()
        rows = assign(paths, weights())[number - 1]
        prefix.with_suffix('.assigned').write_text('\n'.join(rows) + '\n', encoding='utf-8')
        print(f'BEGIN rig-shard {key} elapsed_s=0 count={len(rows)} ledger={digest} cpu={cpu_model()}')
        return
    require(action == 'finish', 'expected begin or finish')
    elapsed = (time.monotonic_ns() - int(start.read_text(encoding='ascii'))) / 1e9
    print(f'END rig-shard {key} elapsed_s={elapsed:.3f}')
    require(os.environ.get('STD_TEST_OUTCOME') == 'success', f'{key}: std-test did not succeed')
    paths, digest = inventory()
    rows = observed.read_text(encoding='utf-8').splitlines()
    require(rows == assign(paths, weights())[number - 1], f'{key}: completed entries differ from assignment')
    report = encode(key, paths, digest, rows)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        print(f'{key}={report}', file=output)
    print(f'PASS rig-shard {key} count={len(rows)} ledger={digest}')


if __name__ == '__main__':
    main(sys.argv[1])

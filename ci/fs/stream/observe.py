"""Check exact directory sets and bound peak memory independently of the oracle."""
import errno
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MIB = 1024 * 1024
SIZES = (0, 1, 8192, 8193, 100000, 250000)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def run(*args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=180, **kwargs)
    require(result.returncode == 0 and not result.stderr,
            (args, result.returncode, result.stdout[:300], result.stderr[:500]))
    return result.stdout.splitlines()


def peak(parent, *args):
    lines = run(parent, *args)
    require(lines and re.fullmatch(r'PEAK [0-9]+', lines[-1]), lines[:4])
    return lines[:-1], int(lines[-1].split()[1])


def verify_set(lines, expected):
    require(len(lines) == len(expected) + 1 and lines[-1] == f'COUNT {len(expected)}',
            ('entry count', len(lines), lines[-1:]))
    # Pop each expected name once: a duplicate cannot hide an omission.
    remaining = expected.copy()
    for line in lines[:-1]:
        kind, encoded = line.split()
        name = bytes.fromhex(encoded)
        require(name in remaining and remaining.pop(name) == int(kind), ('entry', line))
    require(not remaining, ('missing', len(remaining)))


def check_peak(floor, touch, small, large):
    require(0 <= floor < 8 * MIB and touch >= floor + 48 * MIB, ('measurement controls', floor, touch))
    require(0 < small <= 32 * MIB and 0 < large <= 32 * MIB and large - small <= 4 * MIB,
            ('working set', small, large))


def raw(binary, root):
    directory = root / 'raw'
    directory.mkdir()
    (directory / 'sub').mkdir()
    (directory / 'link').symlink_to('sub')
    (directory / 'broken').symlink_to('missing')
    (directory / 'space and\nnewline').touch()
    expected = {b'sub': 1, b'link': 3, b'broken': 3, b'space and\nnewline': 0}
    odd = b'raw-\xff'
    try:
        with open(os.path.join(os.fsencode(directory), odd), 'xb'):
            pass
    except OSError as exc:
        if sys.platform != 'darwin' or exc.errno not in (errno.EILSEQ, errno.EINVAL):
            raise
        print('RAW filesystem rejected non-UTF-8 creation errno', exc.errno, file=sys.stderr)
    else:
        expected[odd] = 0
        print('RAW non-UTF-8 name created', file=sys.stderr)
    verify_set(run(binary, 'dump', directory), expected)


def mutation(binary, root, mode):
    directory = root / mode
    directory.mkdir()
    for i in range(8):
        (directory / f'e{i}').touch()
    # A root process can bypass directory search permissions. Drop to an
    # unprivileged identity only in the child, using a private scratch copy.
    opts = {}
    if mode == 'deny' and os.geteuid() == 0:
        copy = root / 'unprivileged'
        shutil.copyfile(binary, copy)
        copy.chmod(0o755)
        os.chown(directory, 65534, 65534)
        opts = dict(cwd=root, user=65534, group=65534, extra_groups=[])
        root.chmod(0o711)
        binary, directory = './unprivileged', mode
    try:
        lines = run(binary, mode, directory, **opts)
    finally:
        (root / mode).chmod(0o700)
    row = 'denied errno=13' if mode == 'deny' else 'not_found errno=2'
    require(lines == [f'FAULT {row} retired=true terminal=true'], (mode, lines))


def live(binary, root):
    parent = root / 'peak'
    run('cc', '-O2', '-o', parent, Path(__file__).with_name('peak.c'))
    _, floor = peak(parent, 'floor')
    _, touch = peak(parent, 'touch')
    print('RSS floor', floor, 'touch', touch, file=sys.stderr)
    raw(binary, root)
    print('PASS stream-raw')
    for mode in ('vanish', 'deny'):
        mutation(binary, root, mode)
        print('PASS stream-' + mode)
    directory = root / 'wide'
    directory.mkdir()
    names = {}
    peaks = {}
    for size in SIZES:
        for j in range(len(names), size):
            name = f'n{j:09d}'
            with open(directory / name, 'xb'):
                pass
            names[name.encode()] = 0
        if size == 1:
            lines = run(binary, 'handles', directory)
            match = re.fullmatch(r'FD before=(\d+) after=(\d+)', lines[0]) if len(lines) == 1 else None
            require(match and int(match[1]) >= 3 and match[1] == match[2], lines)
            print('PASS stream-handles')
        if size in (8192, 250000):
            lines, peaks[size] = peak(parent, binary, 'walk', directory)
            require(lines == [f'COUNT {size}'], lines[:3])
            print('RSS entries', size, 'bytes', peaks[size], file=sys.stderr)
        verify_set(run(binary, 'dump', directory), names)
        print('SET verified', size, file=sys.stderr)
    print('PASS stream-sets')
    check_peak(floor, touch, peaks[8192], peaks[250000])
    print('PASS stream-rss')


def main():
    binary = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        if sys.platform in ('win32', 'freebsd'):
            require(run(binary, 'walk', root) == ['UNSUPPORTED'], 'expected unsupported')
            print('PASS stream-unsupported')
        else:
            live(binary, root)


if __name__ == '__main__':
    main()

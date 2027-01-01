#!/usr/bin/env python3
"""Verify SHA-256 long-message vectors (1,000,000 'a' and 1 GiB) and release Ir/byte budget.

Builds one release subject against this checkout's std.x.crypto.sha2 (public API only):
  - 'long': 1,000,000 x 'a' (FIPS 180-4) and the 1 GiB message (64-byte text
    "abcdefgh...hijklmno" repeated 16,777,216 times, digest 50e72a0e...fcd055e) inside a
    64 KiB capped region.
  - 'bench': streams 1 MiB (16 x 64 KiB chunks) through update256 + final256 + to_hex;
    when valgrind is present on Linux, asserts total release callgrind Ir/byte <= 70.0.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MAX_IR_PER_BYTE = 70.0

SUBJECT = r'''
use std.env
use std.x.crypto.sha2

fn check_million_a() -> bool {
    var chunk = List[byte]()
    (mut chunk).reserve(1000)
    var i: int = 0
    while i < 1000 {
        (mut chunk).push(97 as byte)
        i = i + 1
    }
    var got = ""
    region scratch(cap: 65536) {
        var st = sha2.new256()
        var n: int = 0
        while n < 1000 {
            sha2.update256(mut st, chunk)
            n = n + 1
        }
        got = copy sha2.to_hex(sha2.final256(take st))
    }
    got == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
}

fn check_one_gib() -> bool {
    let blk = "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmno".bytes()
    var chunk = List[byte]()
    (mut chunk).reserve(65536)
    var r: int = 0
    while r < 1024 {
        for b in blk { (mut chunk).push(b) }
        r = r + 1
    }
    var got = ""
    region scratch(cap: 65536) {
        var st = sha2.new256()
        var n: int = 0
        while n < 16384 {
            sha2.update256(mut st, chunk)
            n = n + 1
        }
        got = copy sha2.to_hex(sha2.final256(take st))
    }
    got == "50e72a0e26442fe2552dc3938ac58658228c0cbfb1d2ca872ae435266fcd055e"
}

fn bench_one_mib() -> bool {
    let blk = "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmno".bytes()
    var chunk = List[byte]()
    (mut chunk).reserve(65536)
    var r: int = 0
    while r < 1024 {
        for b in blk { (mut chunk).push(b) }
        r = r + 1
    }
    var ok = false
    region scratch(cap: 65536) {
        var st = sha2.new256()
        var n: int = 0
        while n < 16 {
            sha2.update256(mut st, chunk)
            n = n + 1
        }
        let hex = sha2.to_hex(sha2.final256(take st))
        ok = hex.len == 64
    }
    ok
}

fn main() -> int {
    let args = env.args()
    if args.len != 1 { return 2 }
    if args[0] == "long" {
        if !check_million_a() { return 1 }
        if !check_one_gib() { return 2 }
        print("PASS sha256-long")
        return 0
    }
    if args[0] == "bench" {
        if !bench_one_mib() { return 1 }
        return 0
    }
    2
}
'''


def source(_root=None):
    return SUBJECT.lstrip()


def check_long(text):
    if text.splitlines() != ['PASS sha256-long']:
        raise ValueError(('sha256-long', text))


def check_ir(total_ir):
    ir_per_byte = total_ir / (1024 * 1024)
    if total_ir <= 0 or ir_per_byte > MAX_IR_PER_BYTE:
        raise ValueError(
            f'sha256-work total_ir={total_ir} ir_per_byte={ir_per_byte:.2f} (max {MAX_IR_PER_BYTE:.1f})'
        )
    return ir_per_byte


def callgrind_ir(binary, arg, scratch):
    out = scratch / 'callgrind.out'
    p = subprocess.run(
        ['valgrind', '-q', '--tool=callgrind', '--cache-sim=no', '--branch-sim=no',
         f'--callgrind-out-file={out}', str(binary), arg],
        capture_output=True, text=True, timeout=300,
    )
    if p.returncode != 0:
        raise RuntimeError(f'callgrind failed exit={p.returncode}: {p.stderr}')
    for line in out.read_text(errors='replace').splitlines():
        if line.startswith('summary:'):
            return int(line.split()[1])
    raise RuntimeError('callgrind summary line missing')


def check_work(binary, scratch, release=True):
    if release and sys.platform == 'linux' and shutil.which('valgrind'):
        total_ir = callgrind_ir(binary, 'bench', scratch)
        ir_per_byte = check_ir(total_ir)
        print(
            f'PASS sha256-work total_ir={total_ir} ir_per_byte={ir_per_byte:.2f} (max {MAX_IR_PER_BYTE:.1f})',
            file=sys.stderr, flush=True,
        )
    else:
        p = subprocess.run([str(binary), 'bench'], capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise ValueError(f'sha256-work-run exit={p.returncode}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--wolf', type=Path, default=ROOT / '.wolf-bin/wolf')
    ap.add_argument('--std-root', type=Path, default=ROOT / 'std')
    ap.add_argument('--skip-1gib', action='store_true')
    args = ap.parse_args()

    wolf = args.wolf.resolve(strict=True)
    std_root = args.std_root.resolve(strict=True)

    with tempfile.TemporaryDirectory(prefix='sha256-work-') as tmp:
        root = Path(tmp)
        src = root / 'main.lu'
        src.write_text(source(ROOT), encoding='utf-8')
        binary = root / 'subject'
        build = subprocess.run(
            [str(wolf), 'build', '--release', '--std-root', str(std_root),
             '--no-cache', '--deny-warnings', str(src), '-o', str(binary)],
            capture_output=True, text=True, timeout=300,
        )
        if build.returncode != 0:
            print(f'FAIL sha256-build\n{build.stdout}{build.stderr}', file=sys.stderr)
            return 1

        if not args.skip_1gib:
            p = subprocess.run([str(binary), 'long'], capture_output=True, text=True, timeout=300)
            if p.returncode != 0:
                print(f'FAIL sha256-long exit={p.returncode} out={p.stdout!r} err={p.stderr!r}')
                return 1
            check_long(p.stdout)
            print('PASS sha256-long (1M a + 1 GiB)', flush=True)

        check_work(binary, root, release=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Build the registered native subjects and verify their complete transcripts."""
import argparse
import collections
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORK = 'ci/crypto/p256-public-verify-work.py'
SHA256_WORK = 'ci/crypto/sha256-work.py'
STREAM = ('ci/fs/stream/main.lu', 'ci/fs/stream/observe.py')
# A package that declares one capability, and its manifest.
CAPS = ('ci/caps/env/main.lu', 'ci/caps/env/wolf.pkg')
# The machine's name, compared with what the system says it is.
HOST = ('ci/os/host_name.lu',)
# Hosts that answer `unsupported` for the directory stream. The release tier
# targets Linux x86-64 and macOS arm64 only, so the stream subject is built in
# release where the stream is served and its memory is measured, and in the
# default tier where only the refusal is checked.
UNSERVED = ('win32', 'freebsd')
GROUPS = (
    ('ci/crypto/retention.lu',),
    ('ci/tls/closure/main.lu', 'ci/tls/closure/peer.py'),
    ('ci/tls/alerts/main.lu', 'ci/tls/alerts/peer.py'),
    ('ci/term/main.lu', 'ci/term/observe.py'),
    (WORK,),
    (SHA256_WORK,),
    STREAM,
    CAPS,
    HOST,
)
PROGRAMS = tuple(path for group in GROUPS for path in group)
EXPECTED = {
    'stream': ['PASS stream-' + name for name in ('raw', 'vanish', 'deny', 'handles', 'sets', 'rss')],
    CAPS[0]: ['env alone: true'],
    'stream-unsupported': ['PASS stream-unsupported'],
    'caps': [
        'P384 rejects-small=true accepts-roomy=true',
        'RSA4096 rejects-small=true accepts-roomy=true',
    ],
    'ci/tls/closure/peer.py': [
        'PASS peer-clean end=closed bytes=1',
        'PASS peer-fin end=truncated bytes=1',
    ],
    'ci/tls/alerts/peer.py': [
        "PASS tls12-plain-protocol-version-no-downgrade ('no-session', 9, 'refused=70:protocol_version bytes=0')",
        "PASS tls12-alpn-protocol-version-no-downgrade ('no-session', 9, 'refused=70:protocol_version bytes=0')",
        "PASS tls13-plain ('TLSv1.3', 0, 'verified bytes=1')",
        "PASS tls13-alpn ('TLSv1.3', 0, 'verified bytes=1')",
        "PASS fin-plain ('fin', 9, 'refused=closed bytes=0')",
        "PASS fin-alpn ('fin', 9, 'refused=closed bytes=0')",
    ],
    'ci/term/observe.py': [
        'PASS off-direct-attr False', 'PASS off-direct-wire 410a420a',
        'PASS off-round-attr False', 'PASS off-round-wire 410a420a', 'PASS off-exit-attr False',
        'PASS on-direct-attr True', 'PASS on-direct-wire 410d0a420d0a',
        'PASS on-round-attr True', 'PASS on-round-wire 410d0a420d0a', 'PASS on-exit-attr True',
    ],
}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def transcript(name, status, text):
    require(status == 0 and text.splitlines() == EXPECTED[name], (name, status, text))


def retention(arm, status, text):
    if arm == 'caps':
        return transcript(arm, status, text)
    lines = text.splitlines()
    require(status == 0 and len(lines) == 27, (arm, status, text))
    for r in range(3):
        total = 0
        for i in range(8):
            line = lines.pop(0)
            m = re.fullmatch(f'CALL {arm} {r} {i} ok=true charge=([0-9]+) live=(-?[0-9]+)', line)
            require(m, line)
            charge = int(m[1])
            if arm == 'noop':
                require(charge == 0 and int(m[2]) == 0, line)
            elif i == 2:
                require(0 < charge <= 3200000, line)
            elif i == 4:
                require(0 < charge <= 8000000, line)
            total += charge
        require(lines.pop(0) == f'ROUND {arm} {r} charge={total}', (arm, r, total))


class ObserverFailure(Exception):
    """The subject built, but its observer failed or returned an invalid transcript."""


def host_name(platform, system, text):
    """`system` is the kernel's node name, or None where the call is `unsupported`."""
    require((system is None) == (platform == 'win32'), (platform, system))
    require(text == ('row unsupported\n' if system is None else f'name [{system}]\n'),
            'std.os.host_name does not answer what the system does')


def run_package(wolf, root, env):
    """`env` alone must build and run; with nothing declared the same build must be refused."""
    package = root / 'package'
    package.mkdir()
    shutil.copyfile(ROOT / CAPS[0], package / 'main.lu')
    manifest = (ROOT / CAPS[1]).read_text(encoding='utf-8')
    declared = 'capabilities: [env],'
    require(manifest.count(declared) == 1, manifest)

    def build(text, binary):
        (package / 'wolf.pkg').write_text(text, encoding='utf-8')
        command = [wolf, 'build', 'main.lu', '--std-root', ROOT / 'std', '--no-cache', '--deny-warnings', '-o', binary]
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              cwd=package, env=env, timeout=180)

    suffix = '.exe' if os.name == 'nt' else ''
    binary = root / ('declared' + suffix)
    result = build(manifest, binary)
    require(result.returncode == 0, (result.returncode, result.stdout, result.stderr))
    ran = subprocess.run([binary], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         cwd=root, env=env, timeout=180)
    transcript(CAPS[0], ran.returncode, ran.stdout)
    # The control: the capability check itself is on.
    result = build(manifest.replace(declared, 'capabilities: [],'), root / ('bare' + suffix))
    require(result.returncode != 0 and 'E1504' in result.stderr and '`env` capability' in result.stderr,
            ('an undeclared capability was not refused', result.returncode, result.stderr))


def run_group(wolf, group):
    with tempfile.TemporaryDirectory(prefix='wolf-std-native-') as scratch:
        root = Path(scratch)
        home = root / 'home'
        home.mkdir()
        env = dict(os.environ, HOME=str(home), SHELL='/bin/sh', TMPDIR=scratch, TEMP=scratch, TMP=scratch)
        if group == CAPS:
            return run_package(wolf, root, env)
        build = root / 'build'
        build.mkdir()
        source = build / 'main.lu'
        if group == (WORK,):
            probe = runpy.run_path(str(ROOT / WORK))
            source.write_text(probe['source'](ROOT), encoding='utf-8')
        elif group == (SHA256_WORK,):
            probe = runpy.run_path(str(ROOT / SHA256_WORK))
            source.write_text(probe['source'](ROOT), encoding='utf-8')
        else:
            shutil.copyfile(ROOT / group[0], source)
        binary = build / ('subject.exe' if os.name == 'nt' else 'subject')

        def run(command):
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                    cwd=root, env=env, timeout=180)
            if result.returncode:
                raise ValueError((result.returncode, result.stdout, result.stderr))
            if group == STREAM and result.stderr:
                print(result.stderr, end='', file=sys.stderr)
            return result.stdout

        command = [wolf, 'build', source, '--std-root', ROOT / 'std', '--no-cache', '--deny-warnings', '-o', binary]
        use_release = group in (STREAM, (SHA256_WORK,)) and sys.platform not in UNSERVED
        if use_release:
            command.append('--release')
        run(command)
        print('BUILT', group[0], 'sha256=' + hashlib.sha256(binary.read_bytes()).hexdigest(), file=sys.stderr)
        if group == (WORK,):
            probe['check'](run([binary]))
            probe['check_module'](ROOT / 'std/x/crypto/p256')
        elif group == (SHA256_WORK,):
            probe['check_long'](run([binary, 'long']))
            probe['check_work'](binary, root, release=use_release)
        elif group == HOST:
            # Never printed: a runner's name is nobody's business.
            host_name(sys.platform, os.uname().nodename if hasattr(os, 'uname') else None, run([binary]))
        elif len(group) == 1:
            for arm in ('noop', 'ambient', 'caps'):
                retention(arm, 0, run([binary, arm]))
        else:
            observer = group[1]
            try:
                lines = run([sys.executable, '-I', ROOT / observer, binary]).splitlines()
                if observer.startswith('ci/tls/'):
                    for stem in ('root', 'other-root', 'leaf'):
                        require(lines and lines[0].startswith('CERT ' + stem + ' '), ('missing certificate', stem))
                        lines.pop(0)
                if group == STREAM:
                    key = 'stream-unsupported' if sys.platform in UNSERVED else 'stream'
                    transcript(key, 0, '\n'.join(lines))
                    for line in lines:
                        print(line, file=sys.stderr)
                else:
                    transcript(observer, 0, '\n'.join(lines))
            except Exception as exc:
                raise ObserverFailure(observer) from exc


def dispatch(registrations, platform, run):
    # A subject and its observer are one execution but two required paths.
    # Omitting one registration must not suppress evidence for its partner.
    count = collections.Counter(registrations)
    errors = set(count).difference(PROGRAMS)
    if errors:
        print('Unexpected registrations:', sorted(errors), file=sys.stderr)
    for group in GROUPS:
        reason = ''
        if platform == 'win32' and group[0].startswith(('ci/term/', 'ci/tls/')):
            reason = ('requires POSIX PTYs and termios' if group[0].startswith('ci/term/')
                      else 'OpenSSL 3 loopback profile is Linux/macOS only')
        failed = None
        if not reason and any(count[p] for p in group):
            try:
                run(group)
            except ObserverFailure as exc:
                failed = group[1]
                print(failed, repr(exc.__cause__), file=sys.stderr)
            except Exception as exc:
                failed = group[0]
                print(failed, repr(exc), file=sys.stderr)
        for path in group:
            if count[path] != 1 or failed:
                if failed:
                    detail = 'observation failed' if path == failed else f'blocked by {failed}'
                else:
                    detail = 'duplicate' if count[path] else 'not wired'
                print(f'FAIL native-case {path}: {detail}')
                errors.add(path)
            elif reason:
                print(f'SKIP native-case {path}: {reason}')
            else:
                print(f'PASS native-case {path}')
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wolf', required=True, type=Path)
    parser.add_argument('programs', nargs='*')
    args = parser.parse_args()
    wolf = args.wolf.resolve(strict=True)
    return dispatch(args.programs, sys.platform, lambda group: run_group(wolf, group))


if __name__ == '__main__':
    sys.exit(main())

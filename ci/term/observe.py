"""Observe output mapping on fresh PTYs. Pass the subject command as argv."""
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def current(slave):
    flags = termios.tcgetattr(slave)[1]
    require(flags & termios.OPOST, 'OPOST lost')
    return bool(flags & termios.ONLCR)


def through(master, last):
    data = b''
    deadline = time.monotonic() + 10
    while not data.endswith(last):
        remaining = deadline - time.monotonic()
        require(remaining > 0 and select.select([master], [], [], remaining)[0], ('timeout', data))
        piece = os.read(master, 32)
        require(piece and len(piece) + len(data) <= 32, ('wire', data, piece))
        data += piece
    return data


def one(command, case, on, root):
    master, slave = pty.openpty()
    try:
        attrs = termios.tcgetattr(slave)
        attrs[1] = termios.OPOST | (termios.ONLCR if on else 0)
        attrs[3] = (attrs[3] | termios.ICANON) & ~(termios.ECHO | termios.ECHONL)
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        require(current(slave) == on, 'seed failed')
        (root / 'slave').write_text(os.ttyname(slave))
        (root / 'case').write_text(case)
        proc = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        error = None
        try:
            if case == 'exit':
                require(through(master, b'R') == b'R', 'missing inversion marker')
                require(current(slave) != on, 'mapping not inverted while child is alive')
        except Exception as exc:
            error = exc
        finally:
            if case == 'exit':
                require(os.write(master, b'G\n') == 2, 'short acknowledgement')
        out, err = proc.communicate(timeout=25)
        require(proc.returncode == 0 and not err, (proc.returncode, out, err))
        if '--checked' in command:
            record = json.loads(out)
            require(record['verdict'] == 'exit(0)' and not record['diagnostics'] and
                    not record['warnings'], record)
        else:
            require(not out, out)
        if error is not None:
            raise error
        if case == 'exit':
            require(through(master, b'E') == b'E', 'restore did not run')
            return {'exit-attr': current(slave)}
        observed = current(slave)
        # A separate sentinel terminates the read even if CR bytes were added.
        require(os.write(slave, b'A\nB\n!') == 5, 'short test write')
        wire = through(master, b'!')[:-1]
        return {case + '-attr': observed, case + '-wire': wire.hex()}
    finally:
        os.close(master)
        os.close(slave)


def main():
    command = sys.argv[1:]
    failures = 0
    with tempfile.TemporaryDirectory() as temp:
        for on in (False, True):
            setting = 'on' if on else 'off'
            for case in ('direct', 'round', 'exit'):
                root = Path(temp) / (setting + '-' + case)
                root.mkdir()
                try:
                    facts = one(command, case, on, root)
                except Exception as exc:
                    print('ERROR', setting, case, repr(exc))
                    failures += 1
                    continue
                for key, observed in facts.items():
                    expected = on if key.endswith('attr') else ('410d0a420d0a' if on else '410a420a')
                    good = observed == expected
                    print('PASS' if good else 'FAIL', setting + '-' + key, observed)
                    failures += int(not good)
    return failures


if __name__ == '__main__':
    sys.exit(main())

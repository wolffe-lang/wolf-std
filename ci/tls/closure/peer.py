"""Check close_notify versus a bare FIN on loopback using a native build of main.lu."""
import datetime
import os
from pathlib import Path
import runpy
import socket
import ssl
import subprocess
import sys
import tempfile


def finish_tcp(peer):
    # detach preserves O_NONBLOCK on the descriptor, not the timeout
    # on its Python wrapper. Restore the timeout before draining the peer.
    with socket.socket(fileno=peer.detach()) as raw:
        raw.settimeout(20)
        raw.shutdown(socket.SHUT_WR)
        while raw.recv(4096):
            pass


def one(binary, pki, root, clean):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.num_tickets = 0
    ctx.load_cert_chain(pki / 'leaf.pem', pki / 'leaf.key')
    for name in ('random.bin', 'scalar.bin'):
        (root / name).write_bytes(os.urandom(32))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(20)
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
        argv = [binary, '127.0.0.1:%d' % listener.getsockname()[1], pki / 'root.der', now, '1', 'Q']
        with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as log:
            with subprocess.Popen(argv, cwd=root, stdout=log) as p:
                failure = None
                try:
                    conn, _ = listener.accept()
                    with conn:
                        conn.settimeout(20)
                        with ctx.wrap_socket(conn, server_side=True) as peer:
                            if peer.recv(1) != b'Q':
                                raise ValueError('missing request')
                            peer.sendall(b'A')
                            if clean:
                                peer.unwrap().close()
                            else:
                                finish_tcp(peer)
                except Exception as exc:
                    failure = exc
                p.wait(timeout=25)
                log.seek(0)
                out = log.read()
                if failure is not None or p.returncode != 0:
                    raise RuntimeError((repr(failure), p.returncode, out)) from failure
                return out.strip()


def main():
    fixture = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'fixture.py'))
    binary = Path(sys.argv[1]).resolve(strict=True)
    openssl, _ = fixture['tls_tools']('tls-closure', ('HAS_TLSv1_3',))
    if not openssl:
        return 75
    os.umask(0o077)
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        pki = root / 'pki'
        pki.mkdir()
        fixture['keygen'](openssl, pki)
        for name, expected in [('clean', 'closed'), ('fin', 'truncated')]:
            here = root / name
            here.mkdir()
            try:
                result = one(binary, pki, here, name == 'clean')
            except Exception as exc:
                result = repr(exc)
            good = result == 'end=' + expected + ' bytes=1'
            print('PASS' if good else 'FAIL', 'peer-' + name, result)
            failures += int(not good)
    return failures


if __name__ == '__main__':
    sys.exit(main())

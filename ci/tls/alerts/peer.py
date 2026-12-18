"""Run a native build of main.lu against fresh TLS 1.2-only and TLS 1.3 peers."""
import datetime
import os
from pathlib import Path
import runpy
import socket
import ssl
import subprocess
import sys
import tempfile


def serve(listener, mode, ctx, alpn):
    conn, _ = listener.accept()
    with conn:
        conn.settimeout(20)
        if mode == 'fin':
            # Read the whole ClientHello before closing the TCP stream.
            with conn.makefile('rb') as stream:
                header = stream.read(5)
                if len(header) != 5 or header[0] != 22:
                    raise ValueError('missing handshake')
                length = int.from_bytes(header[3:], 'big')
                hello = stream.read(length)
                if len(hello) != length or hello[:1] != b'\x01':
                    raise ValueError('incomplete hello')
            return 'fin'
        try:
            peer = ctx.wrap_socket(conn, server_side=True)
        except ssl.SSLError as exc:
            if mode == 'tls12' and exc.reason == 'UNSUPPORTED_PROTOCOL':
                return 'no-session'
            raise
        with peer:
            if mode != 'tls13' or peer.version() != 'TLSv1.3':
                raise ValueError('unexpected session: ' + str(peer.version()))
            if peer.selected_alpn_protocol() != ('h2' if alpn else None):
                raise ValueError('wrong ALPN selection')
            if peer.recv(1) != b'Q':
                raise ValueError('missing request')
            peer.sendall(b'A')
            if peer.recv(1) != b'':
                raise ValueError('unexpected trailing data')
            return 'TLSv1.3'


def one(binary, pki, root, mode, profile):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    v = ssl.TLSVersion.TLSv1_2 if mode == 'tls12' else ssl.TLSVersion.TLSv1_3
    ctx.minimum_version = ctx.maximum_version = v
    ctx.num_tickets = 0
    ctx.load_cert_chain(pki / 'leaf.pem', pki / 'leaf.key')
    ctx.set_alpn_protocols(['h2'])
    for name in ('random.bin', 'scalar.bin'):
        (root / name).write_bytes(os.urandom(32))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(20)
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
        argv = [binary, '127.0.0.1:%d' % listener.getsockname()[1], pki / 'root.der', now, profile]
        with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as log:
            with subprocess.Popen(argv, cwd=root, stdout=log) as proc:
                error = None
                try:
                    server = serve(listener, mode, ctx, profile == 'alpn')
                except Exception as exc:
                    error = exc
                proc.wait(timeout=25)
                log.seek(0)
                out = log.read().strip()
                if error is not None:
                    raise RuntimeError((repr(error), proc.returncode, out)) from error
                return server, proc.returncode, out


def main():
    fixture = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'fixture.py'))
    binary = Path(sys.argv[1]).resolve(strict=True)
    openssl, _ = fixture['find_openssl']()
    if not openssl or not (ssl.HAS_TLSv1_3 and ssl.HAS_TLSv1_2 and ssl.HAS_ALPN):
        return 75
    os.umask(0o077)
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        pki = root / 'pki'
        pki.mkdir()
        fixture['keygen'](openssl, pki)
        for mode, expect in [('tls12', ('no-session', 9, 'refused=70:protocol_version bytes=0')),
                             ('tls13', ('TLSv1.3', 0, 'verified bytes=1')),
                             ('fin', ('fin', 9, 'refused=closed bytes=0'))]:
            for profile in ('plain', 'alpn'):
                label = mode + '-' + profile
                if mode == 'tls12':
                    label += '-protocol-version-no-downgrade'
                here = root / label
                here.mkdir()
                try:
                    result = one(binary, pki, here, mode, profile)
                except Exception as exc:
                    result = repr(exc)
                print('PASS' if result == expect else 'FAIL', label, result)
                failures += int(result != expect)
    return failures


if __name__ == '__main__':
    sys.exit(main())

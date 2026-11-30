#!/usr/bin/env python3
"""Container-only, pinned binary ALPN oracle; no third-party TLS source.

Run with Python -I. Both endpoints use container loopback. All generated
identities and private keys remain in the supplied container-local scratch.
"""
import argparse
import concurrent.futures
import datetime
import hashlib
import os
from pathlib import Path
import selectors
import shutil
import socket
import subprocess
import sys

PINS = {
    "/usr/bin/openssl": "b4f547c0f16272d1cc7f870330a6f2c243710c335e7a99c734ff7a0c6fdb2503",
    "/usr/lib/x86_64-linux-gnu/libssl.so.3": "a40e7b67489bbd257e432c700ff8f6a1ad796425b5eccecdc2930127fdd86624",
    "/usr/lib/x86_64-linux-gnu/libcrypto.so.3": "6866ed711dab8927e1bf82bf1cd30e828bdfc34f3cc1e83b1c9eb01ce6c37d9a",
}
PROFILE = ["-tls1_3", "-ciphersuites", "TLS_CHACHA20_POLY1305_SHA256", "-groups", "X25519", "-sigalgs", "ed25519"]


def run(cmd, cwd, env=None, timeout=90, input=None):
    result = subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, input=input, capture_output=True, timeout=timeout)
    return result


def checked(cmd, cwd):
    result = run(cmd, cwd)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[:4000])
    return result.stdout


def build(wolf, source, std, scratch, name):
    root = scratch / "build" / name
    root.mkdir(parents=True)
    shutil.copyfile(source, root / "main.lu")
    checked([wolf, "build", "--std-root", std, root / "main.lu", "-o", root / "probe"], scratch)
    return root / "probe"


def keygen(scratch):
    checked(["openssl", "genpkey", "-algorithm", "ED25519", "-out", "root.key"], scratch)
    checked(["openssl", "req", "-new", "-x509", "-key", "root.key", "-out", "root.pem", "-days", "2", "-subj", "/CN=Local TLS test root", "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign"], scratch)
    checked(["openssl", "genpkey", "-algorithm", "ED25519", "-out", "leaf.key"], scratch)
    checked(["openssl", "req", "-new", "-key", "leaf.key", "-out", "leaf.csr", "-subj", "/CN=localhost"], scratch)
    (scratch / "leaf.ext").write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost\n")
    checked(["openssl", "x509", "-req", "-in", "leaf.csr", "-CA", "root.pem", "-CAkey", "root.key", "-CAcreateserial", "-days", "2", "-extfile", "leaf.ext", "-out", "leaf.pem"], scratch)
    for stem in ["root", "leaf"]:
        checked(["openssl", "x509", "-in", stem + ".pem", "-outform", "DER", "-out", stem + ".der"], scratch)
    der = checked(["openssl", "pkey", "-in", "leaf.key", "-outform", "DER"], scratch)
    if len(der) != 48 or not der.startswith(bytes.fromhex("302e020100300506032b657004220420")):
        raise RuntimeError("unexpected generated Ed25519 seed encoding")
    (scratch / "leaf-seed.bin").write_bytes(der[-32:])
    for name in ["random.bin", "scalar.bin", "server-random.bin", "server-scalar.bin"]:
        (scratch / name).write_bytes(os.urandom(32))


def base_env(scratch):
    env = {"PATH": os.environ["PATH"], "HOME": str(scratch / "home"), "TMPDIR": str(scratch / "temp"), "SHELL": "/bin/sh", "ALPN_ROOT": str(scratch / "root.der"), "ALPN_NOW": datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S")}
    Path(env["HOME"]).mkdir(exist_ok=True)
    Path(env["TMPDIR"]).mkdir(exist_ok=True)
    return env


def capture(probe, mode, scratch, env):
    def receive(listener):
        with listener.accept()[0] as peer:
            peer.settimeout(30)
            wire = b""
            while len(wire) < 5:
                data = peer.recv(5 - len(wire))
                if not data:
                    return wire
                wire += data
            length = int.from_bytes(wire[3:5], "big")
            while len(wire) < 5 + length:
                data = peer.recv(5 + length - len(wire))
                if not data:
                    raise RuntimeError("truncated ClientHello")
                wire += data
            return wire
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(30)
        local = dict(env, ALPN_ADDR=f"127.0.0.1:{listener.getsockname()[1]}", ALPN_MODE=mode)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(receive, listener)
            result = run([probe], scratch, local)
            return result, future.result(timeout=35)


def offer(wire):
    msg = wire[5:]
    pos = 39 + msg[38]
    pos += 2 + int.from_bytes(msg[pos:pos + 2], "big")
    pos += 1 + msg[pos]
    end = pos + 2 + int.from_bytes(msg[pos:pos + 2], "big")
    pos += 2
    if end != len(msg):
        raise RuntimeError("bad CH extension container")
    names = []
    while pos < end:
        kind = int.from_bytes(msg[pos:pos + 2], "big")
        size = int.from_bytes(msg[pos + 2:pos + 4], "big")
        data = msg[pos + 4:pos + 4 + size]
        if kind == 16:
            if int.from_bytes(data[:2], "big") != len(data) - 2:
                raise RuntimeError("bad ALPN offer length")
            cur = 2
            while cur < len(data):
                n = data[cur]
                names.append(data[cur + 1:cur + 1 + n])
                cur += 1 + n
            if cur != len(data):
                raise RuntimeError("truncated ALPN name")
        pos += 4 + size
    return names


def openssl_server(probe, selection, expected, scratch, env):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    cmd = ["openssl", "s_server", "-accept", f"127.0.0.1:{port}", "-cert", "leaf.pem", "-key", "leaf.key", "-quiet", *PROFILE]
    if selection:
        cmd += ["-alpn", selection]
    server = subprocess.Popen(cmd, cwd=scratch, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        # Inspect the isolated network namespace's listen state without
        # accepting a sacrificial TLS connection that could consume stdin.
        for attempt in range(200):
            listening = False
            for table in ["/proc/net/tcp", "/proc/net/tcp6"]:
                for line in Path(table).read_text().splitlines()[1:]:
                    fields = line.split()
                    if int(fields[1].split(":")[1], 16) == port and fields[3] == "0A":
                        listening = True
            if listening:
                break
            if server.poll() is not None:
                raise RuntimeError("s_server exited before listening")
            import time
            time.sleep(.01)
        else:
            raise RuntimeError("s_server did not listen within the startup budget")
        server.stdin.write(b"server-data")
        server.stdin.flush()
        result = run([probe], scratch, dict(env, ALPN_ADDR=f"127.0.0.1:{port}", ALPN_MODE="offer"))
    finally:
        server.terminate()
        output, errors = server.communicate(timeout=10)
    text = result.stdout.decode(errors="replace")
    if expected == "no_application_protocol":
        ok = result.returncode != 0 and "complete=no_application_protocol" in text
    else:
        ok = result.returncode == 0 and f"selected={expected}" in text and "application=ok" in text and b"client-data" in output
    if not ok:
        print(f"probe exit={result.returncode}: {text!r}; server stdout={output!r}; stderr={errors.decode(errors='replace')!r}", flush=True)
    return ok


def openssl_client(server_probe, selection, expected, mode, scratch, env):
    server = subprocess.Popen([server_probe], cwd=scratch, env=dict(env, ALPN_ADDR="127.0.0.1:0", ALPN_SERVER_MODE=mode), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(server.stdout, selectors.EVENT_READ)
            if not ready.select(20):
                raise RuntimeError("fixture did not report readiness")
        line = server.stdout.readline().decode().strip()
        if not line.startswith("ready="):
            raise RuntimeError("fixture startup failed: " + line)
        port = int(line.split("=")[1])
        cmd = ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-CAfile", "root.pem", "-verify_hostname", "localhost", "-verify_return_error", "-ign_eof", *PROFILE]
        if selection:
            cmd += ["-alpn", selection]
        result = run(cmd, scratch, env, input=b"client-data")
        server_out, server_err = server.communicate(timeout=20)
    finally:
        if server.poll() is None:
            server.terminate()
            server.communicate(timeout=10)
    text = (result.stdout + result.stderr).decode(errors="replace")
    if expected == "no_application_protocol":
        # This exact binary renders the unregistered error string as
        # reason(1120), but also reports the wire alert description 120.
        ok = result.returncode != 0 and "SSL alert number 120" in text and b"refused=no_application_protocol" in server_out
    else:
        negotiated = "No ALPN negotiated" if expected == "none" else f"ALPN protocol: {expected}"
        ok = result.returncode == 0 and server.returncode == 0 and negotiated in text and "server-data" in text and b"application=ok" in server_out
    if not ok:
        print(f"s_client exit={result.returncode}: {text!r}; fixture exit={server.returncode}: {server_out!r}; stderr={server_err!r}", flush=True)
    return ok


def require_private_scratch(path):
    device = os.stat(path.parent).st_dev
    identifier = f"{os.major(device)}:{os.minor(device)}"
    for entry in Path("/proc/self/mountinfo").read_text().splitlines():
        mounted, filesystem = entry.split(" - ", 1)
        if mounted.split()[2] == identifier and filesystem.split()[0] == "tmpfs":
            return
    raise RuntimeError("test identities require container-private tmpfs scratch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wolf", type=Path, required=True)
    parser.add_argument("--std-root", type=Path, required=True)
    parser.add_argument("--baseline-std", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    if not Path("/run/.containerenv").exists():
        parser.error("run only inside the isolated correctness container")
    for path, digest in PINS.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise RuntimeError("oracle digest mismatch: " + path)
    version = checked(["openssl", "version"], args.scratch.parent).decode().strip()
    if version != "OpenSSL 3.0.13 30 Jan 2024 (Library: OpenSSL 3.0.13 30 Jan 2024)":
        raise RuntimeError("oracle version mismatch")
    scratch = args.scratch.resolve()
    require_private_scratch(scratch)
    scratch.mkdir(parents=True, exist_ok=False)
    os.chmod(scratch, 0o700)
    here = Path(__file__).resolve().parent
    wolf, std, baseline = args.wolf.resolve(), args.std_root.resolve(), args.baseline_std.resolve()
    keygen(scratch)
    env = base_env(scratch)
    probe = build(wolf, here / "client.lu", std, scratch, "client")
    server = build(wolf, here / "server.lu", std, scratch, "server")
    old = build(wolf, here / "legacy.lu", baseline, scratch, "baseline")
    legacy = build(wolf, here / "legacy.lu", std, scratch, "legacy")
    bad = 0
    def row(name, fn):
        nonlocal bad
        print("START " + name, flush=True)
        try:
            ok = bool(fn())
        except Exception as error:
            print(type(error).__name__ + ": " + str(error), flush=True)
            ok = False
        print(("PASS " if ok else "FAIL ") + name, flush=True)
        print(f"END {name} exit={0 if ok else 1}", flush=True)
        bad += not ok
    captured = []
    def empty_equal():
        for binary, mode in [(old, "legacy"), (legacy, "legacy"), (probe, "empty")]:
            result, wire = capture(binary, mode, scratch, env)
            if result.returncode:
                return False
            captured.append(wire)
        return captured[0] == captured[1] == captured[2] and offer(captured[0]) == []
    row("alpn-empty-clienthello-equal", empty_equal)
    def ordered():
        result, wire = capture(probe, "capture", scratch, env)
        return result.returncode == 0 and offer(wire) == [b"h2", b"http/1.1"]
    row("alpn-offer-h2-http11", ordered)
    def boundary():
        result, wire = capture(probe, "long", scratch, env)
        names = offer(wire)
        if result.returncode or len(wire) != 16389 or len(names) != 64 or names[-1] != b"y" * 109:
            return False
        result, wire = capture(probe, "over", scratch, env)
        return result.returncode != 0 and wire == b"" and b"begin=invalid" in result.stdout
    row("alpn-long-list-limit", boundary)
    for name, selected, expected in [("h2", "h2,http/1.1", "h2"), ("http11", "http/1.1,h2", "http/1.1"), ("no-overlap", "other", "no_application_protocol"), ("no-alpn", None, "none")]:
        row("alpn-openssl-server-" + name, lambda s=selected, e=expected: openssl_server(probe, s, e, scratch, env))
    for name, offered, expected, mode in [("h2", "h2,http/1.1", "h2", "h2"), ("http11", "h2,http/1.1", "http/1.1", "http11"), ("no-overlap", "other", "no_application_protocol", "h2"), ("no-alpn", None, "none", "h2")]:
        row("alpn-openssl-client-" + name, lambda s=offered, e=expected, m=mode: openssl_client(server, s, e, m, scratch, env))
    return int(bool(bad))

if __name__ == "__main__":
    sys.exit(main())

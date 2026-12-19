#!/usr/bin/env python3
"""ci/tls/fixture.py: the native TLS client gate (Linux and macOS).

`cargo xtask tls-client` runs this file and reads its column-0 lines:
PASS <row>, FAIL <row> <detail>, NOT-RUN <row> reason=<why>, plus TOOL,
SUBJECT, CASE and SUMMARY lines. It exits 0 only when every row in
manifest.json passed.

Admission rows (pure, always run): case isolation, argv census, env
isolation and case identity, compared with the committed manifest. The
static gate-wiring row reads the workflow and xtask sources. The live rows
(native positive, native negative control, hello drain, script consumption,
key retirement) run only after admission is green; otherwise each is
NOT-RUN, never counted.

Every take makes fresh throwaway Ed25519 CAs and a localhost leaf in a 0700
scratch directory with 0600 keys, serves them from Python's ssl module (an
OpenSSL black box, TLS 1.3 only, session tickets off) on 127.0.0.1 port 0,
and runs the subject built from this checkout's std with the pinned wolf.
No real hosts, keys or network beyond loopback. Missing TLS 1.3 tooling is
INFRA-NOT-RUN (exit 75), never a skip or a pass.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MANIFEST = json.loads((HERE / "manifest.json").read_text())
REQUEST = b"GET /fixture HTTP/1.1"
BODY = b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\nok"
TICKETS = 0
ENV_KEYS = ["HOME", "LC_ALL", "PATH", "SHELL", "TMPDIR"]
CASES = [
    {"name": "native-positive", "root": "root.der", "expect": "ok"},
    {"name": "native-negative-control", "root": "other-root.der", "expect": "refused"},
]
ADMISSION = ["tls-fixture-case-isolation", "tls-fixture-argv-census", "tls-fixture-env-isolation", "tls-fixture-identity"]
LIVE = ["tls-fixture-drains-hello", "tls-fixture-script-consumed", "tls-fixture-native-positive",
        "tls-fixture-native-negative-control", "tls-fixture-key-retirement"]
ROWS = ADMISSION + ["tls-fixture-gate-wiring"] + LIVE


def argv_for(case):
    """A fresh list per call, so no case can see another case's argv."""
    return ["{subject}", "{addr}", "{pki}/" + case["root"], "{now}", str(len(BODY)), REQUEST.decode()]


def env_for(case, casedir):
    """Only ENV_KEYS reach the subject; HOME and TMPDIR are the case's own."""
    return {"PATH": os.environ.get("PATH", ""), "HOME": str(casedir / "home"), "TMPDIR": str(casedir / "tmp"),
            "SHELL": "/bin/sh", "LC_ALL": "C"}


def identity(case, argv, env):
    blob = {"case": case["name"], "argv": argv, "env": sorted(env), "root": case["root"], "expect": case["expect"],
            "request": hashlib.sha256(REQUEST).hexdigest(), "body": hashlib.sha256(BODY).hexdigest(), "tickets": TICKETS}
    return hashlib.sha256(json.dumps(blob, sort_keys=True).encode()).hexdigest()


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run(cmd, cwd, env=None, timeout=120):
    return subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, capture_output=True, timeout=timeout)


def checked(cmd, cwd):
    r = run(cmd, cwd)
    if r.returncode != 0:
        raise RuntimeError("%s exited %d: %s" % (cmd[1] if len(cmd) > 1 else cmd[0], r.returncode, r.stderr.decode(errors="replace")[-400:]))
    return r.stdout


def find_openssl():
    """The first OpenSSL 3 (or newer) command line; LibreSSL lacks this profile."""
    names = [os.environ.get("TLS_FIXTURE_OPENSSL", ""), shutil.which("openssl") or "",
             "/opt/homebrew/opt/openssl@3/bin/openssl", "/usr/local/opt/openssl@3/bin/openssl"]
    for name in names:
        if name and Path(name).is_file():
            r = run([name, "version"], ROOT)
            m = re.match(r"OpenSSL (\d+)\.", r.stdout.decode(errors="replace"))
            if r.returncode == 0 and m and int(m.group(1)) >= 3:
                return name, r.stdout.decode().strip()
    return None, None


def tls_tools(profile, required, extra=()):
    """Report the actual interpreter and CLI in this peer's process."""
    openssl, version = find_openssl()
    flags = {name: getattr(ssl, name, False) for name in ("HAS_TLSv1_3", "HAS_TLSv1_2", "HAS_ALPN")}
    missing = [] if openssl else ["openssl-cli>=3"]
    missing.extend(name for name in required if not flags[name])
    missing.extend(name for name, available in extra if not available)
    if missing:
        print(f"INFRA-NOT-RUN {profile} missing={','.join(missing)} python={sys.version.split()[0]} "
              f"ssl={ssl.OPENSSL_VERSION!r} openssl={openssl!r} version={version!r}",
              *(f"{k}={v}" for k, v in flags.items()), file=sys.stderr)
        return None, version
    return openssl, version


def keygen(openssl, pki):
    """Two unrelated throwaway Ed25519 roots and a localhost leaf under the first."""
    def o(*args):
        return checked([openssl, *args], pki)
    for stem, cn in [("root", "Throwaway TLS gate root"), ("other-root", "Unrelated throwaway root")]:
        o("genpkey", "-algorithm", "ED25519", "-out", stem + ".key")
        o("req", "-new", "-x509", "-key", stem + ".key", "-out", stem + ".pem", "-days", "2", "-subj", "/CN=" + cn,
          "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign")
        o("x509", "-in", stem + ".pem", "-outform", "DER", "-out", stem + ".der")
    o("genpkey", "-algorithm", "ED25519", "-out", "leaf.key")
    o("req", "-new", "-key", "leaf.key", "-out", "leaf.csr", "-subj", "/CN=localhost")
    (pki / "leaf.ext").write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                                  "extendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost\n")
    o("x509", "-req", "-in", "leaf.csr", "-CA", "root.pem", "-CAkey", "root.key", "-CAcreateserial", "-days", "2",
      "-extfile", "leaf.ext", "-out", "leaf.pem")
    for stem in ["root", "other-root", "leaf"]:
        dates = o("x509", "-in", stem + ".pem", "-noout", "-dates", "-fingerprint", "-sha256").decode().split()
        print("CERT %s %s sha256-der=%s" % (stem, " ".join(dates), sha256_file(pki / (stem + ".der")) if stem != "leaf" else "-"))


def serve(listener, ctx, rec):
    """Accept one connection, drain the complete ClientHello, then run the script."""
    try:
        listener.settimeout(30)
        conn, _ = listener.accept()
        conn.settimeout(20)
        with conn:
            head, need = b"", -1
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                head = conn.recv(1 << 16, socket.MSG_PEEK)
                if not head or (len(head) >= 5 and len(head) >= 5 + int.from_bytes(head[3:5], "big")):
                    break
                time.sleep(0.005)
            if len(head) >= 9:
                need = 5 + int.from_bytes(head[3:5], "big")
                rec["hello"] = (len(head) >= need and head[0] == 0x16 and head[5] == 0x01
                                and 4 + int.from_bytes(head[6:9], "big") <= need - 5)
            rec["hello_bytes"] = need
            try:
                tls = ctx.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError) as e:
                rec["handshake"] = "failed:%s" % (getattr(e, "reason", None) or type(e).__name__)
                return
            rec["handshake"] = "ok"
            with tls:
                data = b""
                while len(data) < len(REQUEST):
                    part = tls.recv(len(REQUEST) - len(data))
                    if not part:
                        break
                    data += part
                rec["received"] = data
                if data == REQUEST:
                    tls.sendall(BODY)
                    rec["sent"] = len(BODY)
                    try:
                        rec["after"] = repr(tls.recv(1))
                    except (ssl.SSLError, OSError) as e:
                        rec["after"] = type(e).__name__
    except Exception as e:  # recorded and judged, never swallowed into a pass
        rec["error"] = repr(e)


def live_case(case, argv, subject, pki, casedir, now):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.num_tickets = TICKETS
    ctx.load_cert_chain(pki / "leaf.pem", pki / "leaf.key")
    for d in ["home", "tmp"]:
        (casedir / d).mkdir(parents=True)
    for name in ["random.bin", "scalar.bin"]:
        (casedir / name).write_bytes(os.urandom(32))
    rec = {}
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        addr = "127.0.0.1:%d" % listener.getsockname()[1]
        t = threading.Thread(target=serve, args=(listener, ctx, rec))
        t.start()
        real = [a.replace("{subject}", str(subject)).replace("{addr}", addr).replace("{pki}", str(pki)).replace("{now}", now) for a in argv]
        r = run(real, casedir, env_for(case, casedir), timeout=60)
        t.join(40)
    out = r.stdout.decode(errors="replace").strip()
    rec.update(exit=r.returncode, out=out, alive=t.is_alive())
    m = re.search(r"app_bytes=(\d+)", out)
    rec["app_bytes"] = int(m.group(1)) if m else -1
    print("CASE %s exit=%d out=%r server=%s" % (case["name"], r.returncode, out,
          {k: rec.get(k) for k in ("hello", "hello_bytes", "handshake", "sent", "after", "error")}))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wolf", type=Path)
    ap.add_argument("--std-root", type=Path, default=ROOT / "std")
    ap.add_argument("--identity", action="store_true", help="print each case's argv and identity, run nothing")
    a = ap.parse_args()
    results = {}

    def row(name, ok, detail=""):
        results[name] = "PASS" if ok else "FAIL"
        print(("PASS %s" % name) if ok else ("FAIL %s %s" % (name, detail)), flush=True)

    os.environ["TLS_FIXTURE_CANARY"] = "must-not-reach-the-subject"
    built = [list(argv_for(c)) for c in CASES]
    envs = [env_for(c, Path("/case") / c["name"]) for c in CASES]
    ids = {c["name"]: identity(c, built[i], envs[i]) for i, c in enumerate(CASES)}
    if a.identity:
        print(json.dumps({"argv": built, "identity": ids}, indent=2))
        return 0
    want_argv = MANIFEST["argv"]
    row("tls-fixture-case-isolation", all(argv_for(c) == want_argv[i] for i, c in enumerate(CASES))
        and all(argv_for(c) is not argv_for(c) for c in CASES), "a case's argv is not its own")
    row("tls-fixture-argv-census", built == want_argv, "argv %r != manifest %r" % (built, want_argv))
    row("tls-fixture-env-isolation", all(sorted(e) == ENV_KEYS and "TLS_FIXTURE_CANARY" not in e
                                         and e["HOME"].startswith("/case/%s/" % c["name"]) for c, e in zip(CASES, envs))
        and envs[0]["HOME"] != envs[1]["HOME"], "environment leaks between the fixture and a case")
    row("tls-fixture-identity", ids == MANIFEST["identity"] and len(set(ids.values())) == len(CASES),
        "identity %r != manifest" % ids)

    wf = (ROOT / ".github/workflows/ci.yml").read_text()
    gates = re.search(r"^  gates:\n(.*?)(?=^  [a-z][a-z-]*:\n)", wf, re.M | re.S)
    step = re.search(r"^      - name: tls-client[^\n]*\n((?:        .*\n)+)", gates.group(1) if gates else "", re.M)
    rs = (ROOT / "xtask/src/tls_client.rs")
    rust_rows = set(re.findall(r'"(tls-fixture-[a-z-]+)"', rs.read_text())) if rs.is_file() else set()
    main_rs = (ROOT / "xtask/src/main.rs").read_text()
    row("tls-fixture-gate-wiring", bool(step) and "        run: cargo xtask tls-client\n" in step.group(1)
        and "if:" not in step.group(1) and "continue-on-error" not in step.group(1)
        and 'command: "cargo xtask tls-client"' in (ROOT / "xtask/src/workflow.rs").read_text()
        and main_rs.count("=> tls_client::tls_client()") >= 2 and rust_rows == set(MANIFEST["rows"]) == set(ROWS),
        "the gates job, workflow::CI_STEPS, xtask's dispatch or its required rows miss the TLS client gate")

    def not_run(reason):
        for name in LIVE:
            results[name] = "NOT-RUN"
            print("NOT-RUN %s reason=%s" % (name, reason))

    openssl, version = tls_tools("tls-fixture", ("HAS_TLSv1_3",), (
        ("python-openssl", ssl.OPENSSL_VERSION.startswith("OpenSSL ")),
        ("wolf", a.wolf and a.wolf.is_file()),
    ))
    if not all(results[n] == "PASS" for n in ADMISSION):
        not_run("admission-red")
    elif not openssl:
        print("INFRA-NOT-RUN tls-fixture python-ssl=%r tls13=%s openssl=%r wolf=%s" % (
            ssl.OPENSSL_VERSION, getattr(ssl, "HAS_TLSv1_3", False), version, a.wolf))
        not_run("infrastructure")
    else:
        print("TOOL openssl %s %s sha256=%s" % (openssl, version, sha256_file(openssl)))
        print("TOOL python %s ssl=%s tickets=%d" % (sys.version.split()[0], ssl.OPENSSL_VERSION, TICKETS))
        old = os.umask(0o077)
        scratch = Path(tempfile.mkdtemp(prefix="tls-fixture-"))
        modes = {}
        try:
            pki, build = scratch / "pki", scratch / "build"
            pki.mkdir()
            build.mkdir()
            keygen(openssl, pki)
            modes = {p.name: p.stat().st_mode & 0o777 for p in pki.glob("*.key")}
            modes["scratch"] = scratch.stat().st_mode & 0o777
            shutil.copyfile(HERE / "subject.lu", build / "main.lu")
            checked([a.wolf, "build", "--std-root", a.std_root.resolve(), build / "main.lu", "-o", build / "subject"], build)
            print("SUBJECT sha256=%s source=%s std=%s" % (sha256_file(build / "subject"), sha256_file(HERE / "subject.lu"), a.std_root.resolve()))
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S")
            recs = [live_case(c, built[i], build / "subject", pki, scratch / "case" / c["name"], now) for i, c in enumerate(CASES)]
        except Exception as e:  # a build or tool failure is red by name, never a pass
            print("LIVE-ERROR %r" % e)
            recs = [{"error": repr(e)}, {"error": repr(e)}]
        finally:
            os.umask(old)
            keys_before = sorted(p.name for p in scratch.rglob("*.key"))
            for p in scratch.rglob("*.key"):
                p.unlink()
            keys_after = sorted(p.name for p in scratch.rglob("*.key"))
            shutil.rmtree(scratch, ignore_errors=True)
        pos, neg = recs
        row("tls-fixture-drains-hello", all(r.get("hello") is True and r.get("hello_bytes", 0) > 5 for r in recs),
            "a case ended before the peer held a complete ClientHello")
        row("tls-fixture-script-consumed", pos.get("received") == REQUEST and pos.get("sent") == len(BODY)
            and pos.get("app_bytes") == len(BODY) and not pos.get("alive") and "error" not in pos,
            "the scripted request or response was not consumed whole")
        row("tls-fixture-native-positive", pos.get("exit") == 0 and pos.get("out") == "outcome=ok app_bytes=%d" % len(BODY)
            and pos.get("handshake") == "ok", "the subject did not complete the verified exchange")
        row("tls-fixture-native-negative-control", neg.get("exit") == 3
            and neg.get("out") == "outcome=refused row=%s app_bytes=0" % MANIFEST["negative_row"]
            and str(neg.get("handshake", "")).startswith("failed:") and "sent" not in neg and "received" not in neg
            and not neg.get("alive"), "the subject did not refuse the unrelated root before any application data")
        row("tls-fixture-key-retirement", keys_before == ["leaf.key", "other-root.key", "root.key"] and keys_after == []
            and not scratch.exists() and modes.get("scratch") == 0o700
            and all(v == 0o600 for k, v in modes.items() if k != "scratch")
            and not any(".key" in tok for argv in built for tok in argv),
            "keys %r -> %r, modes %r" % (keys_before, keys_after, modes))

    counts = {k: list(results.values()).count(k) for k in ("PASS", "FAIL", "NOT-RUN")}
    print("SUMMARY tls-fixture pass=%d fail=%d not-run=%d of %d" % (counts["PASS"], counts["FAIL"], counts["NOT-RUN"], len(ROWS)))
    if counts["FAIL"]:
        return 1
    return 0 if counts["PASS"] == len(ROWS) else 75


if __name__ == "__main__":
    sys.exit(main())

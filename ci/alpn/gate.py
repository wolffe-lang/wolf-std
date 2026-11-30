#!/usr/bin/env python3
"""Record the repository's complete local gate without hiding leaf exits.

The caller supplies a committed snapshot, pinned binaries and an isolated
container. This wrapper does not fetch tools, change source or start a
background job. The log is exclusively created and never overwritten.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--baseline-std", type=Path, required=True)
    parser.add_argument("--oracle-scratch", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.head):
        parser.error("head must be the full committed snapshot identity")
    if not Path("/run/.containerenv").exists():
        parser.error("run only inside an isolated correctness container")
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, CARGO_BUILD_JOBS="2", CARGO_NET_OFFLINE="true", STD_TEST_TIMEOUT_SECS="300", SHELL="/bin/sh")
    required = ["WOLF_BIN", "LUPIN_BIN", "CARGO_HOME", "CARGO_TARGET_DIR", "TMPDIR", "HOME"]
    if any(not env.get(key) for key in required):
        parser.error("explicit pinned binaries and isolated build directories are required")
    manifest = root / "ci/alpn/rig.json"
    for relative, expected in json.loads(manifest.read_text()).items():
        source = root / relative
        actual = {"sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "mode": stat.S_IMODE(source.stat().st_mode)}
        if actual != expected:
            parser.error("rig bytes or mode changed: " + relative)
    cgroup = Path("/sys/fs/cgroup")
    memory = int((cgroup / "memory.max").read_text())
    quota, period = map(int, (cgroup / "cpu.max").read_text().split())
    if memory > 4 * 1024 ** 3 or int((cgroup / "memory.swap.max").read_text()) != 0 or quota > 2 * period:
        parser.error("container exceeds the approved CPU/memory/swap caps")
    if sorted(p.name for p in Path("/sys/class/net").iterdir()) != ["lo"]:
        parser.error("evidence requires a loopback-only network namespace")
    if os.getpgrp() == 1:
        parser.error("tests that read their own process group need the gate outside group 1: run the container with an init")
    try:
        checkout = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        changes = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        parser.error("the snapshot must be a git checkout and the image must carry git")
    if checkout != args.head or changes:
        parser.error("the snapshot must be a clean checkout of the recorded head")
    private_device = os.stat(args.oracle_scratch.resolve().parent).st_dev
    identifier = f"{os.major(private_device)}:{os.minor(private_device)}"
    mounts = [entry.split(" - ", 1) for entry in Path("/proc/self/mountinfo").read_text().splitlines()]
    if not any(left.split()[2] == identifier and right.split()[0] == "tmpfs" for left, right in mounts):
        parser.error("oracle identities require container-private tmpfs scratch")
    if shutil.disk_usage(args.oracle_scratch.resolve().parent).total < 256 * 1024 ** 2:
        parser.error("the oracle's private scratch holds four test programs: give it at least 256 MiB")
    clang = env.get("WOLF_CLANG") or shutil.which("clang", path=env["PATH"])
    found = subprocess.run([clang, "--version"], capture_output=True, text=True).stdout if clang else ""
    major = re.search(r"clang version (\d+)", found)
    if not major or int(major[1]) < 15:
        parser.error("the codegen leaf's release tier needs clang 15 or newer on PATH or in WOLF_CLANG")
    if shutil.disk_usage(root).free < 35 * 1024 ** 3:
        parser.error("less than 35 GiB free for the complete take")
    leaves = re.findall(r'name: "([^"]+)"', (root / "xtask/src/workflow.rs").read_text().split("pub const CI_STEPS:", 1)[1].split("];", 1)[0])
    with args.log.open("x") as log:
        def emit(line):
            print(line, file=log, flush=True)
            if not line.startswith("  "):
                print(line, flush=True)
        manifest_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
        emit(f"RECORD repo=wolf-std head={args.head} preflight=ok workers=2 memory={memory} rig={manifest_hash}")
        emit("START build-xtask")
        active = "build-xtask"
        seen = []
        green = False
        child = subprocess.Popen(["cargo", "xtask", "ci"], cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in child.stdout:
            text = line.rstrip("\n")
            if text.startswith("==> "):
                emit(f"END {active} exit=0")
                active = text[4:]
                emit("START " + active)
                seen.append(active)
            else:
                emit("  " + text)
                if active in ("std-test", "doc-examples", "ulp") and text:
                    print(f"progress {active}: {text[:120]}", flush=True)
                if text == "ci: GREEN":
                    green = True
        status = child.wait()
        emit(f"END {active} exit={status}")
        if status or not green or seen[:len(leaves)] != leaves:
            emit("FAIL complete-local-gate")
            return status or 1
        for name, command in [
            ("alpn-identity-admission", ["python3", "-I", "ci/alpn/test_private_scratch.py"]),
            ("tier-planner-tests", ["python3", "-I", "ci/tiers-test.py"]),
            ("local-gate-wiring-tests", ["python3", "-I", "ci/local-gate-test.py"]),
            ("alpn-oracle-format", [env["WOLF_BIN"], "fmt", "--check", "ci/alpn/client.lu", "ci/alpn/server.lu", "ci/alpn/legacy.lu"]),
            ("alpn-oracle", ["python3", "-I", "ci/alpn/run.py", "--wolf", env["WOLF_BIN"], "--std-root", str(root / "std"), "--baseline-std", str(args.baseline_std), "--scratch", str(args.oracle_scratch)]),
        ]:
            emit("START " + name)
            child = subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in child.stdout:
                emit("  " + line.rstrip("\n"))
            status = child.wait()
            emit(f"END {name} exit={status}")
            if status:
                return status
        emit("PASS complete-local-gate")
    return 0

if __name__ == "__main__":
    sys.exit(main())

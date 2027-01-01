//! Native integration programs are not ledger entries. The gate must see
//! one result per path, even when a subject and its observer run together.

use crate::{bins, exec, repo_root};
use std::process::Command;
use std::time::Duration;

const REQUIRED: &[&str] = &[
    "ci/crypto/retention.lu",
    "ci/tls/closure/main.lu",
    "ci/tls/closure/peer.py",
    "ci/tls/alerts/main.lu",
    "ci/tls/alerts/peer.py",
    "ci/term/main.lu",
    "ci/term/observe.py",
    "ci/crypto/p256-public-verify-work.py",
    "ci/crypto/sha256-work.py",
    "ci/fs/stream/main.lu",
    "ci/fs/stream/observe.py",
    "ci/caps/env/main.lu",
    "ci/caps/env/wolf.pkg",
    "ci/os/host_name.lu",
];

fn expected(os: &str, path: &str) -> String {
    if os == "windows" && path.starts_with("ci/term/") {
        return format!("SKIP native-case {path}: requires POSIX PTYs and termios");
    }
    if os == "windows" && path.starts_with("ci/tls/") {
        return format!("SKIP native-case {path}: OpenSSL 3 loopback profile is Linux/macOS only");
    }
    format!("PASS native-case {path}")
}

fn verdict(os: &str, status: Option<i32>, timeout: bool, stdout: &str) -> Result<(), String> {
    let mut lines = stdout.lines();
    let mut bad = Vec::new();
    for path in REQUIRED {
        let line = expected(os, path);
        if lines.next() != Some(line.as_str()) {
            bad.push(*path);
        }
    }
    if timeout || status != Some(0) || !bad.is_empty() || lines.next().is_some() {
        return Err(format!(
            "native-cases: incomplete or unexpected results on {os}: status={status:?} timeout={timeout} mismatches={bad:?}"
        ));
    }
    Ok(())
}

pub fn native_cases() -> Result<(), String> {
    let repo = repo_root();
    let wolf = bins::resolve(bins::Impl::Wolf, &repo)
        .ok_or_else(|| "native-cases: no pinned wolf binary".to_string())?;
    let python = std::env::var("PYTHON").unwrap_or_else(|_| "python3".to_string());
    let mut tests = Command::new(&python);
    tests
        .arg("-I")
        .arg(repo.join("ci/native-cases-test.py"))
        .current_dir(&repo);
    let result = exec::run(tests, Duration::from_secs(30))?;
    if result.timed_out || result.status != Some(0) {
        return Err(format!(
            "native-cases self-test failed: {}{}",
            result.stdout, result.stderr
        ));
    }
    let mut cmd = Command::new(python);
    cmd.arg("-I")
        .arg(repo.join("ci/native-cases.py"))
        .arg("--wolf")
        .arg(&wolf.path)
        .current_dir(&repo);
    // Keep the dispatch independent of REQUIRED: a dropped registration
    // must make this gate red rather than silently reducing its coverage.
    cmd.arg("ci/crypto/retention.lu");
    cmd.arg("ci/tls/closure/main.lu");
    cmd.arg("ci/tls/closure/peer.py");
    cmd.arg("ci/tls/alerts/main.lu");
    cmd.arg("ci/tls/alerts/peer.py");
    cmd.arg("ci/term/main.lu");
    cmd.arg("ci/term/observe.py");
    cmd.arg("ci/crypto/p256-public-verify-work.py");
    cmd.arg("ci/crypto/sha256-work.py");
    cmd.arg("ci/fs/stream/main.lu");
    cmd.arg("ci/fs/stream/observe.py");
    cmd.arg("ci/caps/env/main.lu");
    cmd.arg("ci/caps/env/wolf.pkg");
    cmd.arg("ci/os/host_name.lu");
    let got = exec::run(cmd, Duration::from_secs(600))?;
    print!("{}", got.stdout);
    eprint!("{}", got.stderr);
    verdict(std::env::consts::OS, got.status, got.timed_out, &got.stdout)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn report(os: &str) -> String {
        REQUIRED
            .iter()
            .map(|p| expected(os, p))
            .collect::<Vec<_>>()
            .join("\n")
    }

    #[test]
    fn only_windows_permits_the_six_specific_skips() {
        let windows = report("windows");
        assert_eq!(windows.matches("SKIP native-case ").count(), 6);
        assert!(windows.starts_with("PASS native-case ci/crypto/retention.lu\n"));
        assert!(verdict("windows", Some(0), false, &windows).is_ok());
        for os in ["macos", "linux"] {
            assert!(verdict(os, Some(0), false, &windows).is_err());
            assert!(verdict(os, Some(0), false, &report(os)).is_ok());
        }
    }

    #[test]
    fn missing_duplicate_failed_or_unfinished_cases_are_red() {
        let all = report("linux");
        assert_eq!(all.lines().count(), 14);
        for line in all.lines() {
            for substitute in [
                String::new(),
                format!("{line}\n{line}"),
                line.replace("PASS ", "FAIL "),
            ] {
                assert!(verdict("linux", Some(0), false, &all.replace(line, &substitute)).is_err());
            }
        }
        assert!(verdict("linux", Some(1), false, &all).is_err());
        assert!(verdict("linux", None, false, &all).is_err());
        assert!(verdict("linux", Some(0), true, &all).is_err());
    }
}

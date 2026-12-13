//! `cargo xtask tls-client`: the native TLS client gate (`ci/tls/`).
//!
//! It runs `ci/tls/fixture.py` with the pinned wolf against this
//! checkout's `std/`, and passes only when the child exits 0, every row of
//! the live profile printed exactly one `PASS <row>` line, no line says
//! `FAIL`, `NOT-RUN`, `INFRA-NOT-RUN` or `LIVE-ERROR`, and a `SUBJECT`
//! line proves a real native subject was built. A fixture that admits
//! itself without building and running the subject is not a measurement.
//!
//! The live profile covers Linux and macOS. Windows is outside it and says
//! so by name (`NOT-MEASURED`); that exception is keyed on the host this
//! binary was built for, so a Linux or macOS run can never take it.

use crate::{bins, exec, repo_root};
use std::process::Command;
use std::time::Duration;

/// Every row of `ci/tls/manifest.json`, in its order.
pub const ROWS: &[&str] = &[
    "tls-fixture-case-isolation",
    "tls-fixture-argv-census",
    "tls-fixture-env-isolation",
    "tls-fixture-identity",
    "tls-fixture-gate-wiring",
    "tls-fixture-drains-hello",
    "tls-fixture-script-consumed",
    "tls-fixture-native-positive",
    "tls-fixture-native-negative-control",
    "tls-fixture-key-retirement",
];

/// The rows `os` (a `std::env::consts::OS` spelling) must pass, or `None`
/// for the one host outside the live profile.
pub fn required_rows(os: &str) -> Option<&'static [&'static str]> {
    if os == "windows" || os == "macos" {
        None
    } else {
        Some(ROWS)
    }
}

/// Judge one fixture run. `Ok` carries the number of rows that passed.
pub fn verdict(
    status: Option<i32>,
    timed_out: bool,
    stdout: &str,
    required: &[&str],
) -> Result<usize, String> {
    let mut errs = Vec::new();
    if timed_out {
        errs.push("the fixture blew its ceiling".to_string());
    }
    if status != Some(0) {
        errs.push(format!("the fixture exited {status:?}"));
    }
    for line in stdout.lines() {
        if ["FAIL ", "NOT-RUN ", "INFRA-NOT-RUN", "LIVE-ERROR"]
            .iter()
            .any(|p| line.starts_with(p))
        {
            errs.push(line.to_string());
        }
    }
    for row in required {
        let want = format!("PASS {row}");
        let n = stdout.lines().filter(|l| *l == want).count();
        if n != 1 {
            errs.push(format!("row `{row}` passed {n} time(s), want exactly 1"));
        }
    }
    let subject = stdout.lines().any(|l| {
        l.strip_prefix("SUBJECT sha256=").is_some_and(|s| {
            s.len() > 64
                && s.as_bytes()[..64].iter().all(u8::is_ascii_hexdigit)
                && s[64..].starts_with(" source=")
        })
    });
    if !subject {
        errs.push("no SUBJECT line: a fixture-only success is not a TLS measurement".to_string());
    }
    if errs.is_empty() {
        Ok(required.len())
    } else {
        Err(errs.join("\n"))
    }
}

pub fn tls_client() -> Result<(), String> {
    let os = std::env::consts::OS;
    let Some(required) = required_rows(os) else {
        println!(
            "tls-client: NOT-MEASURED on {os}: the live TLS profile covers Linux and macOS; \
             this host keeps its rig and ledger rows"
        );
        return Ok(());
    };
    let repo = repo_root();
    let wolf = bins::resolve(bins::Impl::Wolf, &repo).ok_or_else(|| {
        "tls-client: RED: no pinned wolf binary to build the subject with \
         (acquire the pins or set $WOLF_BIN)"
            .to_string()
    })?;
    let python = std::env::var("PYTHON").unwrap_or_else(|_| "python3".to_string());
    let mut cmd = Command::new(python);
    cmd.arg("-I")
        .arg(repo.join("ci/tls/fixture.py"))
        .arg("--wolf")
        .arg(&wolf.path)
        .arg("--std-root")
        .arg(repo.join("std"))
        .current_dir(&repo);
    let got = exec::run(cmd, Duration::from_secs(600))?;
    print!("{}", got.stdout);
    match verdict(got.status, got.timed_out, &got.stdout, required) {
        Ok(n) => {
            println!(
                "tls-client: {n} row(s) PASS on {os} (wolf from {}); GREEN",
                wolf.source
            );
            Ok(())
        }
        Err(e) => Err(format!(
            "tls-client: RED on {os}\n{e}\n{}",
            got.stderr.trim_end()
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn green() -> String {
        let mut s = String::from("SUBJECT sha256=");
        s.push_str(&"a".repeat(64));
        s.push_str(" source=b std=/x/std\n");
        for r in ROWS {
            s.push_str(&format!("PASS {r}\n"));
        }
        s
    }

    #[test]
    fn every_row_once_and_a_subject_is_green() {
        assert_eq!(verdict(Some(0), false, &green(), ROWS), Ok(ROWS.len()));
    }

    #[test]
    fn a_missing_row_is_red() {
        let out = green().replace("PASS tls-fixture-key-retirement\n", "");
        assert!(verdict(Some(0), false, &out, ROWS).is_err());
    }

    #[test]
    fn a_duplicated_row_is_red() {
        let out = green() + "PASS tls-fixture-native-positive\n";
        assert!(verdict(Some(0), false, &out, ROWS).is_err());
    }

    #[test]
    fn a_nonzero_child_is_red_even_with_every_row() {
        assert!(verdict(Some(1), false, &green(), ROWS).is_err());
        assert!(verdict(None, false, &green(), ROWS).is_err());
        assert!(verdict(Some(0), true, &green(), ROWS).is_err());
    }

    #[test]
    fn fail_not_run_and_infrastructure_lines_are_red() {
        for line in [
            "FAIL tls-fixture-identity x",
            "NOT-RUN tls-fixture-drains-hello reason=admission-red",
            "INFRA-NOT-RUN tls-fixture openssl=None",
            "LIVE-ERROR boom",
        ] {
            let out = green() + line + "\n";
            assert!(verdict(Some(0), false, &out, ROWS).is_err(), "{line}");
        }
    }

    #[test]
    fn a_fixture_only_success_without_a_subject_is_red() {
        let out: String = green()
            .lines()
            .filter(|l| !l.starts_with("SUBJECT"))
            .map(|l| format!("{l}\n"))
            .collect();
        assert!(verdict(Some(0), false, &out, ROWS).is_err());
    }

    #[test]
    fn only_windows_is_outside_the_live_profile() {
        for os in ["linux", "macos", "freebsd", ""] {
            assert_eq!(required_rows(os), Some(ROWS), "{os}");
        }
        assert_eq!(required_rows("windows"), None);
    }

    #[test]
    fn the_rows_are_the_manifest_rows() {
        let manifest = std::fs::read_to_string(repo_root().join("ci/tls/manifest.json")).unwrap();
        let start = manifest.find("\"rows\"").expect("manifest names its rows");
        let list = &manifest[start..start + manifest[start..].find(']').unwrap()];
        let got: Vec<&str> = list
            .split('"')
            .filter(|s| s.starts_with("tls-fixture-"))
            .collect();
        assert_eq!(got, ROWS);
    }
}

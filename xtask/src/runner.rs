//! `cargo xtask std-test` — the dual-implementation loop. Every entry
//! test is staged, then observed under both `lupin conform-run` and
//! `wolf conform-run --checked` (`[proto.invoke]`); records are compared
//! against the directive, the ledger, and — pairwise, wherever two lanes
//! reach run — against each other (`[proto.cmp]`-style). A divergence on
//! std code is a finding for the upstream divergence log, and the reason
//! this track runs two machines at three rungs (`49ac20a` adds the native
//! one).

use crate::bins::{self, Impl};
use crate::directive::{self, Check, ExitExpect};
use crate::exec;
use crate::ledger::{self, Expect};
use crate::record::{self, Record, Verdict};
use crate::stage;
use crate::{anchors, repo_root};
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

/// What one implementation achieved on one test, in ledger vocabulary.
#[derive(Debug, Clone, PartialEq)]
enum Achieved {
    /// The record satisfies the directive's `check:` in full ("run").
    Satisfies,
    Fail(String),
    Unsupported,
}

impl Achieved {
    fn as_expect(&self) -> Expect {
        match self {
            Achieved::Satisfies => Expect::Run,
            Achieved::Fail(c) => Expect::Fail(c.clone()),
            Achieved::Unsupported => Expect::Unsupported,
        }
    }
}

pub fn ledger_check() -> Result<(), String> {
    let repo = repo_root();
    let (tests, ledger) = load_tests_and_ledger(&repo)?;
    let mut errors = Vec::new();
    for t in &tests {
        if !ledger.contains_key(t) {
            errors.push(format!(
                "tests/{t} has no ledger entry — record both columns"
            ));
        }
    }
    for k in ledger.keys() {
        if !tests.contains(k) {
            errors.push(format!("ledger entry `{k}` names no file under tests/"));
        }
    }
    if errors.is_empty() {
        println!("ledger-check: {} test(s), all ledgered", tests.len());
        Ok(())
    } else {
        Err(errors.join("\n"))
    }
}

/// `cargo xtask std-test --lint-conventions` — the mechanical half of
/// `da3fe1b`'s test-authoring conventions (API-CONVENTIONS §13), checked so
/// that they are a gate rather than a wish.
///
/// Five rules, every one of them decidable from the directive block and
/// the file's own code lines. What is NOT here is as deliberate: "happy
/// paths group by theme" and "fixtures are shared" are judgements a lint
/// would have to guess at, and a lint that guesses trains authors to
/// work around it.
pub fn lint_conventions() -> Result<(), String> {
    let repo = repo_root();
    let (tests, _) = load_tests_and_ledger(&repo)?;
    let mut errors = Vec::new();
    for t in &tests {
        let path = repo.join("tests").join(t);
        let src = std::fs::read_to_string(&path).map_err(|e| format!("tests/{t}: {e}"))?;
        let d = directive::parse(&src, &format!("tests/{t}"))?;
        d.validate_entry(&format!("tests/{t}"))?;
        errors.extend(lint_one(t, &d, &src));
    }
    if errors.is_empty() {
        println!(
            "lint-conventions: {} test(s), all conforming (5 rules)",
            tests.len()
        );
        Ok(())
    } else {
        Err(errors.join("\n"))
    }
}

/// Helpers that never return normally — calling one is a trap, so a file
/// that calls one is a trap expectation whatever its directive says.
const TRAPPING_CALLS: &[&str] = &["testing.fail(", "testing.unreachable(", "testing.todo("];

fn lint_one(rel: &str, d: &directive::Directive, src: &str) -> Vec<String> {
    let mut out = Vec::new();
    let check = d.check.clone().expect("validated");
    let (is_trap, kind, stdout) = match &check {
        Check::Run {
            exit: ExitExpect::Trap(k),
            stdout,
        } => (true, k.clone(), stdout.clone()),
        Check::Run { stdout, .. } => (false, None, stdout.clone()),
        _ => (false, None, None),
    };
    // R1: a trap expectation names its KIND. `trap` alone would pass for
    // a program that traps the wrong way, which is the failure a trap
    // test exists to catch ([conf.trap.exit]).
    if is_trap && kind.is_none() {
        out.push(format!(
            "tests/{rel}: `exit=trap` names no kind — write `exit=trap(<kind>)` (§13)"
        ));
    }
    // R2: a trap expectation is its OWN entry file, and the file name
    // says so. The rule a reader can see without opening the file.
    let stem = rel
        .rsplit('/')
        .next()
        .unwrap_or(rel)
        .trim_end_matches(".lu");
    let named_trap = stem.ends_with("_trap") || stem.ends_with("_traps");
    if is_trap && !named_trap {
        out.push(format!(
            "tests/{rel}: expects a trap but is not named `…_trap.lu` — one trap ends the \
             process, so the expectation gets its own file and its own name (§13)"
        ));
    }
    if !is_trap && named_trap {
        out.push(format!(
            "tests/{rel}: named `…_trap.lu` but expects no trap — the name is a promise (§13)"
        ));
    }
    // R3: trap records carry no stdout ([proto.record]), so a `stdout=`
    // beside a trap expectation is a claim nothing checks.
    if is_trap && stdout.is_some() {
        out.push(format!(
            "tests/{rel}: `stdout=` beside a trap expectation — a trap record carries no \
             stdout, so the hash would never be compared (§13)"
        ));
    }
    // R4: every test names what it conforms to; an unanchored test
    // proves something about nothing.
    if d.conforms.is_empty() {
        out.push(format!(
            "tests/{rel}: no `conforms:` line — name the anchors this test holds (§4)"
        ));
    }
    // R5: `fail`/`unreachable`/`todo` never return, so a file that calls
    // one and does not expect a trap is either mis-directed or dead after
    // the call. Comment lines are not code.
    if !is_trap {
        for line in src.lines() {
            let code = line.trim_start();
            if code.starts_with("//") {
                continue;
            }
            for call in TRAPPING_CALLS {
                if code.contains(call) {
                    out.push(format!(
                        "tests/{rel}: calls `{call}…` but expects no trap — these never \
                         return (§13); make it a `…_trap.lu` file"
                    ));
                }
            }
        }
    }
    out
}

fn load_tests_and_ledger(repo: &Path) -> Result<(Vec<String>, ledger::Ledger), String> {
    let ledger_path = repo.join("tests/ledger.toml");
    let text =
        std::fs::read_to_string(&ledger_path).map_err(|e| format!("tests/ledger.toml: {e}"))?;
    let ledger = ledger::parse(&text, "tests/ledger.toml")?;
    let mut tests = Vec::new();
    collect_lu(&repo.join("tests"), &repo.join("tests"), &mut tests)?;
    tests.sort();
    Ok((tests, ledger))
}

fn collect_lu(root: &Path, dir: &Path, out: &mut Vec<String>) -> Result<(), String> {
    let mut entries: Vec<PathBuf> = std::fs::read_dir(dir)
        .map_err(|e| format!("read {}: {e}", stage::show(dir)))?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            collect_lu(root, &path, out)?;
        } else if path.extension().and_then(|e| e.to_str()) == Some("lu") {
            let rel = path
                .strip_prefix(root)
                .map_err(|_| "strip_prefix".to_string())?
                .to_string_lossy()
                .replace('\\', "/");
            out.push(rel);
        }
    }
    Ok(())
}

// Only a hosted shard has an assignment. Local runs still take the whole
// tree. Membership is checked against the complete, sorted inventory.
fn assigned(all: &[String], text: &str) -> Result<Vec<String>, String> {
    let entries: Vec<_> = text.lines().map(str::to_owned).collect();
    if entries.is_empty() || entries.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err("std-test: empty, repeated or unordered shard entries".into());
    }
    for test in &entries {
        if all.binary_search(test).is_err() {
            return Err(format!("std-test: unknown shard entry {test}"));
        }
    }
    Ok(entries)
}

pub fn std_test() -> Result<(), String> {
    let run_start = Instant::now();
    let repo = repo_root();
    let (mut tests, ledger) = load_tests_and_ledger(&repo)?;
    ledger_check()?;
    let shard = match std::env::var("STD_TEST_SHARD") {
        Err(std::env::VarError::NotPresent) => None,
        Ok(part) if part == "1" || part == "2" => {
            let prefix = repo.join(format!("target/std-test-{part}"));
            let text = std::fs::read_to_string(prefix.with_extension("assigned"))
                .map_err(|e| format!("std-test: shard {part} assignment: {e}"))?;
            tests = assigned(&tests, &text)?;
            println!("std-test: shard {part}/2, {} tests", tests.len());
            Some(prefix.with_extension("observed"))
        }
        _ => return Err("std-test: STD_TEST_SHARD must be 1 or 2".into()),
    };
    let registry = anchors::Registry::load(&repo)?;
    let (lupin_pin, wolf_pin) = bins::load_tool_pins(&repo)?;

    let native_rt = bins::native_rt(&repo);
    let mut lanes = Vec::new();
    for (imp, pin) in [
        (Impl::Lupin, &lupin_pin),
        (Impl::Wolf, &wolf_pin),
        (Impl::Native, &wolf_pin),
    ] {
        if imp == Impl::Native && native_rt.is_none() {
            println!(
                "SKIP: {} — the native lane is dark; build it with \
                 `cargo build -p wolf_rt` in a checkout at pin {}",
                bins::native_rt_absence(&repo),
                &wolf_pin.pin[..7.min(wolf_pin.pin.len())]
            );
            lanes.push((imp, None));
            continue;
        }
        match bins::resolve(imp, &repo) {
            Some(r) => {
                println!(
                    "lane {}: {} (source: {})",
                    imp.ledger_name(),
                    stage::show(&r.path),
                    r.source
                );
                lanes.push((imp, Some(r)));
            }
            None => {
                // Silence is what turns a lane dark: the SKIP is
                // structured, names the pin, and says how to light it.
                println!(
                    "SKIP: no {} at pin {} — lane dark; set ${} or place \
                     .wolf-bin/{} (tried ${}, .wolf-bin, PATH)",
                    imp.name(),
                    &pin.pin[..7.min(pin.pin.len())],
                    imp.env_var(),
                    imp.name(),
                    imp.env_var()
                );
                lanes.push((imp, None));
            }
        }
    }

    if shard.is_some() && lanes.iter().any(|(_, binary)| binary.is_none()) {
        return Err("std-test: all three implementations are required for a shard".into());
    }
    let ceiling = Duration::from_secs(exec::timeout_secs());
    let mut reds: Vec<String> = Vec::new();
    let mut forward_tags = 0usize;
    let mut conservatism: Vec<String> = Vec::new();
    let mut unstable: Vec<String> = Vec::new();
    let mut slow_skips: Vec<String> = Vec::new();
    let mut host_rows: Vec<String> = Vec::new();
    let mut divergent_rows: Vec<String> = Vec::new();
    let mut mirror_lag_rows: Vec<String> = Vec::new();
    let mut divergences: Vec<serde_json::Value> = Vec::new();
    // Every lane invocation's wall time, timed-out ones included, so the
    // ceiling's margin is printed on every host on every run (wolf-std#34).
    let mut timings: Vec<(Duration, String)> = Vec::new();
    let mut completed = Vec::with_capacity(tests.len());

    for test in &tests {
        let entry = repo.join("tests").join(test);
        let src = std::fs::read_to_string(&entry).map_err(|e| format!("tests/{test}: {e}"))?;
        let d = directive::parse(&src, &format!("tests/{test}"))?;
        d.validate_entry(&format!("tests/{test}"))?;
        for tag in &d.conforms {
            match registry.classify(tag) {
                Ok(anchors::TagClass::Forward) => forward_tags += 1,
                Ok(anchors::TagClass::Registered) => {}
                Err(e) => reds.push(format!("tests/{test}: {e}")),
            }
        }
        let check = d.check.clone().expect("validated");
        let phase = d.phase.clone().expect("validated");

        let scratch = repo.join("target/stage").join(test.replace('/', "__"));
        let staged = stage::stage_test(&entry, &repo.join("std"), &scratch)?;
        let expect = &ledger[test];
        // A host-scoped cell (#50) is named on EVERY host, the one it
        // applies to and the ones it does not, so the qualification is
        // never quieter than the row.
        for (lane, elsewhere, on_windows) in expect.host_scoped() {
            host_rows.push(format!(
                "host({lane}): {test} — `{on_windows}` on windows, `{elsewhere}` \
                 elsewhere; this host: {}",
                if cfg!(windows) {
                    "windows"
                } else {
                    "not windows"
                }
            ));
        }

        let mut runtime_records: Vec<(Impl, Record)> = Vec::new();
        for (imp, resolved) in &lanes {
            let Some(resolved) = resolved else { continue };
            // A `slow` row (`1d7f630`, lupin-only by the ledger's grammar): the
            // lane's SEMANTICS reach this program (its fast siblings are
            // `run`), its speed does not — the tree-walk would blow the
            // ceiling by minutes, a red-on-timeout would record load
            // rather than depth, and `unsupported` would be a lie. The
            // lane is not invoked; the skip is printed in its own ledger
            // below, louder than a `run`, and is owed a re-measure at
            // every pin bump.
            let want_pre = expect.want(imp.ledger_name(), cfg!(windows));
            if matches!(want_pre, Expect::Slow) {
                println!(
                    "std-test timing tests/{test} [{}] SKIP slow total_ms={}",
                    imp.ledger_name(),
                    run_start.elapsed().as_millis()
                );
                slow_skips.push(format!(
                    "slow({}): {test} — in-lane semantics, skipped at the \
                     {}s ceiling; re-measure at pin bumps (sc16)",
                    imp.ledger_name(),
                    ceiling.as_secs()
                ));
                continue;
            }
            let started = Instant::now();
            let got = invoke(*imp, &resolved.path, &staged, &check, &phase, ceiling);
            // Emit before interpreting the result so a failed or cancelled
            // run still leaves the timings of every completed invocation.
            let elapsed = started.elapsed();
            let label = format!("tests/{test} [{}]", imp.ledger_name());
            println!(
                "std-test timing {label} elapsed_ms={} total_ms={}",
                elapsed.as_millis(),
                run_start.elapsed().as_millis()
            );
            timings.push((elapsed, label));
            let rec = match got {
                Ok(rec) => rec,
                Err(e) => {
                    reds.push(format!("tests/{test} [{}]: {e}", imp.ledger_name()));
                    continue;
                }
            };
            // THE WARNING GATE (`d132ce6`). `conform-run` still rejects
            // `--deny-warnings` (F-0046, re-verified at this pin), so the
            // rig denies them itself: a non-empty `warnings` array is RED
            // on every lane that reports one. Two lanes do now — wolfc
            // since wolf-lang `5fb500e`, lupin since 0.1.6's lint wave — and `6338fec` paid for
            // the absence of this check by committing a signed-zero
            // assertion the compiler had already flagged. Entry file only
            // (F-0053's open half).
            if !rec.warnings.is_empty() {
                reds.push(format!(
                    "tests/{test} [{}]: {} warning(s) — this rig denies warnings \
                     (F-0046/F-0053):\n    {}",
                    imp.ledger_name(),
                    rec.warnings.len(),
                    rec.warnings.join("\n    ")
                ));
            }
            // A `divergent(…)` row (`6550ed6`): the lane executes and its honest
            // observation is a FILED divergence from the directive. Demand
            // exactly the named observation — anything else (a heal
            // included) is red, so the flip to `run` is deliberate — and
            // keep the record out of the cross-lane differ: the divergence
            // is already filed, and re-reporting it every run would bury
            // the differ's real signal.
            if let Expect::Divergent(obs) = want_pre {
                let matched = match obs {
                    ledger::DivObs::Trap(k) => {
                        matches!(&rec.verdict, Verdict::Trap(got) if got == k)
                    }
                    ledger::DivObs::Exit(n) => {
                        matches!(&rec.verdict, Verdict::Exit(got) if got == n)
                    }
                    ledger::DivObs::Stdout => match (&rec.verdict, &check) {
                        (
                            Verdict::Exit(got),
                            Check::Run {
                                exit: ExitExpect::Code(want),
                                stdout: Some(expected),
                            },
                        ) => got == want && !record::stdout_matches(&rec, expected),
                        _ => false,
                    },
                };
                if matched {
                    divergent_rows.push(format!(
                        "divergent({}): {test} — observed the filed divergence \
                         ({obs}); flips to `run` at the release that closes its \
                         finding (sc24)",
                        imp.ledger_name()
                    ));
                } else {
                    reds.push(format!(
                        "tests/{test} [{}]: ledger says `divergent({obs})`, \
                         observed `{}` — the divergence moved (a heal or a new \
                         shape); re-measure and flip the row deliberately{}",
                        imp.ledger_name(),
                        rec.verdict,
                        exit_text(&rec)
                    ));
                }
                continue;
            }
            // A `mirror-lag(E…)` row (#33, F-0121, wolf-std#27): the
            // REFERENCE machine refuses this program STATICALLY where the
            // compiler lanes run it, because the mirror is short of a
            // grammar the compiler has. `fail(…)` is not a word this
            // column has (the loader says so by name), `unsupported`
            // would lie about the machine's semantics, and
            // `divergent(…)` describes what lupin DOES rather than what
            // it refuses — so the row demands exactly the code the
            // mirror answers, and anything else, a HEAL included, is red.
            // That is the whole design: the word retires itself at the
            // mirror release instead of being retired by a reader.
            if let Expect::MirrorLag(code) = want_pre {
                match &rec.verdict {
                    _ if mirror_lag_matches(&rec, code) => mirror_lag_rows.push(format!(
                        "mirror-lag({}): {test} — refused statically with \
                         `fail({code})` at `{}`, where the compiler lanes run; \
                         flips to `run` at the release that mirrors the grammar \
                         (sc46, F-0121)",
                        imp.ledger_name(),
                        rec.phase_reached
                    )),
                    other => reds.push(format!(
                        "tests/{test} [{}]: ledger says `mirror-lag({code})`, \
                         observed `{other}` — the mirror moved (a heal, or a \
                         different code); re-measure and flip the row \
                         deliberately",
                        imp.ledger_name()
                    )),
                }
                continue;
            }
            let achieved = match classify(&rec, &check) {
                Ok(a) => a,
                Err(mismatch) => {
                    reds.push(format!(
                        "tests/{test} [{}]: directive mismatch — {mismatch}",
                        imp.ledger_name()
                    ));
                    continue;
                }
            };
            if matches!(
                rec.verdict,
                Verdict::Exit(_) | Verdict::Trap(_) | Verdict::Ub(_)
            ) {
                runtime_records.push((*imp, rec.clone()));
            }
            let want = expect.want(imp.ledger_name(), cfg!(windows));
            let got = achieved.as_expect();
            if let Expect::Unstable(set) = want {
                // A row the pin answers nondeterministically (`1750278`, F-0048):
                // accepted, and LOUD — every run names it.
                unstable.push(format!(
                    "unstable({}): {test} — observed `{got}` of {{{}}} (F-0048)",
                    imp.ledger_name(),
                    set.iter()
                        .map(|e| e.to_string())
                        .collect::<Vec<_>>()
                        .join(", ")
                ));
            }
            if !ledger::satisfies(want, &got) {
                let direction = match ledger::depth(&got).cmp(&ledger::depth(want)) {
                    std::cmp::Ordering::Greater => {
                        "deeper than the ledger claims — advancement is deliberate: \
                         update tests/ledger.toml in its own commit"
                    }
                    std::cmp::Ordering::Less => {
                        "shallower than the ledger claims — a regression or an \
                         upstream behavior change; investigate before touching the ledger"
                    }
                    std::cmp::Ordering::Equal => "same depth, different outcome",
                };
                reds.push(format!(
                    "tests/{test} [{}]: ledger says `{want}`, observed `{got}` ({direction})",
                    imp.ledger_name()
                ));
            } else {
                match &got {
                    Expect::Unsupported => {
                        conservatism.push(format!("unsupported({}): {test}", imp.ledger_name()))
                    }
                    Expect::Fail(c) => {
                        conservatism.push(format!("rejects({}, {c}): {test}", imp.ledger_name()))
                    }
                    Expect::Run => {}
                    // An OBSERVATION is never unstable — only a ledger row
                    // is (the observation is one run's outcome).
                    Expect::Unstable(_) => unreachable!("an observation is a single outcome"),
                    // A `slow` row is skipped before invocation, so no
                    // observation can carry it either.
                    Expect::Slow => unreachable!("a slow lane is never invoked"),
                    // A `divergent(…)` row is accepted (or reddened) on its
                    // own path above and never reaches this match.
                    Expect::Divergent(_) => {
                        unreachable!("a divergent row is handled before classify")
                    }
                    // A `mirror-lag(E…)` row is accepted (or reddened) on
                    // its own path above, for the same reason.
                    Expect::MirrorLag(_) => {
                        unreachable!("a mirror-lag row is handled before classify")
                    }
                }
            }
        }

        // Where both implementations reach run, diff the records
        // ([proto.cmp]): verdict; trap kind by name; stdout hash. `ub` on
        // one side where the other ran defined is the highest-severity
        // class ([proto.record.ub]).
        for i in 0..runtime_records.len() {
            for j in i + 1..runtime_records.len() {
                let (_, a) = &runtime_records[i];
                let (_, b) = &runtime_records[j];
                let Some(class) = diff_class(a, b) else {
                    continue;
                };
                divergences.push(serde_json::json!({
                    "file": format!("tests/{test}"),
                    "class": class,
                    "a": {"impl": a.impl_name, "verdict": a.verdict.to_string(),
                           "phase_reached": a.phase_reached,
                           "stdout_sha256": a.stdout_sha256,
                           "stdout_inline": a.stdout_inline},
                    "b": {"impl": b.impl_name, "verdict": b.verdict.to_string(),
                           "phase_reached": b.phase_reached,
                           "stdout_sha256": b.stdout_sha256,
                           "stdout_inline": b.stdout_inline},
                }));
                reds.push(divergence_line(test, class, a, b));
            }
        }
        completed.push(test.as_str());
        println!(
            "test tests/{test}: staged, {} lane(s) observed",
            runtime_records.len()
        );
    }

    let ran = completed.len();
    if !divergences.is_empty() {
        let path = repo.join("target/std-test-divergences.jsonl");
        let mut f = std::fs::File::create(&path)
            .map_err(|e| format!("write {}: {e}", stage::show(&path)))?;
        for d in &divergences {
            writeln!(f, "{d}").map_err(|e| e.to_string())?;
        }
        println!("divergence report: {}", stage::show(&path));
    }
    println!(
        "std-test: {ran} test(s); forward tags: {forward_tags}; \
         conservatism ledger: {} entr{}; unstable rows: {}; slow skips: {}; \
         divergent rows: {}; mirror-lag rows: {}; host-scoped cells: {}",
        conservatism.len(),
        if conservatism.len() == 1 { "y" } else { "ies" },
        unstable.len(),
        slow_skips.len(),
        divergent_rows.len(),
        mirror_lag_rows.len(),
        host_rows.len()
    );
    for line in &host_rows {
        println!("  {line}");
    }
    for line in &unstable {
        println!("  {line}");
    }
    for line in &slow_skips {
        println!("  {line}");
    }
    for line in &divergent_rows {
        println!("  {line}");
    }
    for line in &mirror_lag_rows {
        println!("  {line}");
    }
    for line in &conservatism {
        println!("  {line}");
    }
    println!(
        "std-test: the slowest lane invocations against the {}s ceiling \
         (wolf-std#34; STD_TEST_TIMEOUT_SECS overrides):",
        ceiling.as_secs()
    );
    for line in slowest(&timings, SLOWEST_SHOWN, ceiling) {
        println!("  {line}");
    }
    if reds.is_empty() {
        if let Some(path) = shard {
            std::fs::write(&path, completed.join("\n"))
                .map_err(|e| format!("std-test: writing {}: {e}", stage::show(&path)))?;
        }
        println!("std-test: GREEN");
        Ok(())
    } else {
        Err(reds.join("\n"))
    }
}

/// How many rows of the slowest-invocations table every run prints.
const SLOWEST_SHOWN: usize = 8;

/// The `n` slowest lane invocations, slowest first, each with its share
/// of the ceiling. A timed-out invocation is printed at the ceiling or
/// just past it, so a red and a near-miss read the same way. This is the
/// margin wolf-std#34 needed and no run printed: the per-test lines say
/// only that a test finished, and a green says nothing about how close it
/// came to the ceiling.
fn slowest(timings: &[(Duration, String)], n: usize, ceiling: Duration) -> Vec<String> {
    let mut sorted: Vec<&(Duration, String)> = timings.iter().collect();
    sorted.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    let ceil = ceiling.as_secs_f64().max(f64::MIN_POSITIVE);
    sorted
        .into_iter()
        .take(n)
        .map(|(d, what)| {
            let secs = d.as_secs_f64();
            format!("{secs:7.1}s  {:3.0}%  {what}", 100.0 * secs / ceil)
        })
        .collect()
}

fn invoke(
    imp: Impl,
    bin: &Path,
    staged: &stage::Staged,
    check: &Check,
    phase: &str,
    ceiling: Duration,
) -> Result<Record, String> {
    let mut cmd = Command::new(bin);
    // Every lane runs IN the staged package root (`1750278`): the filesystem
    // tier writes real files, so each test gets its own working directory,
    // wiped by staging, outside the source tree. See `stage::Staged::root`.
    cmd.current_dir(&staged.root);
    cmd.arg("conform-run");
    if imp == Impl::Wolf {
        // The compiler's interpreted run rung is `--checked`-gated until
        // wolf-lang `0a68e8c` (miri-lite execution, budget-bounded; a blown budget
        // reports an honest `unsupported`, never a hang).
        cmd.arg("--checked");
    }
    if imp == Impl::Native {
        // The native rung: compile to a native executable, link `wolf_rt`,
        // run it, and read the trap kind off the runtime's stderr
        // contract. Refusals stay honest `unsupported` records.
        cmd.arg("--native");
    }
    // Real std resolution on every lane: the compiler gained
    // `--std-root`/`WOLF_STD` (wolf-lang#1) and lupin 0.1.2 gave the
    // interpreter the same flag (wolf-interp#6) — which is what retired
    // this rig's flat-mirror interim, F-0010.
    cmd.arg("--std-root").arg(staged.std_root.as_os_str());
    // Absolute entry path: the package root is the entry file's
    // directory, and a bare relative name resolves to an empty root.
    cmd.arg(staged.entry.as_os_str());
    if matches!(check, Check::Pass) {
        // `pass` means "stopped at the requested phase, clean"
        // ([proto.record.verdict]) — only reachable with --phase.
        cmd.arg(format!("--phase={phase}"));
    }
    cmd.arg("--json");
    let got = exec::run(cmd, ceiling)?;
    if got.timed_out {
        return Err(format!(
            "timed out after {}s (ceiling; STD_TEST_TIMEOUT_SECS overrides)",
            ceiling.as_secs()
        ));
    }
    // [proto.invoke.exit]: 0 iff a well-formed record was produced; the
    // record — never the front-door exit code — is the interface.
    if got.status != Some(0) {
        return Err(format!(
            "tool error (exit {:?}, no record): {}",
            got.status,
            got.stderr.trim()
        ));
    }
    record::parse(&got.stdout, imp.ledger_name())
}

/// Compare a record against the directive's `check:`. `Ok` classifies in
/// ledger vocabulary; `Err` is a hard directive mismatch (the tool ran
/// the program and disagrees with what the test says happens).
/// Does this record show the mirror-lag the row claims — a STATIC
/// refusal carrying exactly that code?
///
/// Pulled out of `std_test`'s loop so it can be tested in BOTH
/// directions (wolf-std#27 asks for exactly that): the row is satisfied
/// only by `fail(<code>)`, so a different code is red — the mirror
/// moved to a different grammar — and so is every non-refusal, which is
/// what makes the word retire ITSELF on the release that mirrors the
/// clause instead of waiting for a reader to notice.
fn mirror_lag_matches(rec: &Record, code: &str) -> bool {
    matches!(&rec.verdict, Verdict::Fail(got) if got == code)
}

fn classify(rec: &Record, check: &Check) -> Result<Achieved, String> {
    match (&rec.verdict, check) {
        (Verdict::Unsupported, _) => Ok(Achieved::Unsupported),
        (Verdict::Fail(code), Check::Fail(want)) => {
            if code == want {
                Ok(Achieved::Satisfies)
            } else {
                Err(format!("expected fail({want}), observed fail({code})"))
            }
        }
        (Verdict::Fail(code), _) => Ok(Achieved::Fail(code.clone())),
        (Verdict::Pass, Check::Pass) => Ok(Achieved::Satisfies),
        (
            Verdict::Exit(n),
            Check::Run {
                exit: ExitExpect::Code(want),
                stdout,
            },
        ) => {
            if n != want {
                return Err(format!("expected exit({want}), observed exit({n})"));
            }
            match stdout {
                Some(expected) if !record::stdout_matches(rec, expected) => Err(format!(
                    "stdout hash mismatch (expected sha256 of {expected:?} \
                     modulo one trailing newline, observed {:?}){}",
                    rec.stdout_sha256,
                    observed_text(rec)
                )),
                _ => Ok(Achieved::Satisfies),
            }
        }
        (
            Verdict::Trap(kind),
            Check::Run {
                exit: ExitExpect::Trap(want),
                ..
            },
        ) => match want {
            Some(w) if w != kind => Err(format!("expected trap({w}), observed trap({kind})")),
            _ => Ok(Achieved::Satisfies),
        },
        (got, want) => Err(format!("expected {want:?}, observed verdict {got}")),
    }
}

/// What the program actually PRINTED, when the record carries it.
///
/// A byte-exact directive is checked against `stdout_sha256` and that is
/// right: the hash is the contract. But a hash is unreadable, and
/// wolf-std#20 is two windows rows whose divergence has a stable hash
/// and no text — "reproducing needs a windows box (or a runner with a
/// debug step) to print the actual stdout", says the issue, because the
/// rig printed the hash and stopped. `[proto.record]` has carried
/// `stdout_inline` the whole time; a mismatch is exactly the moment to
/// spend it. Capped, so a generated row that prints a megabyte cannot
/// turn one red line into a log nobody reads, and escaped, so a
/// trailing-newline difference is visible rather than invisible.
///
/// #51: the hash-only case says so. `[proto.record.fields]` inlines at
/// most 4096 bytes and hashes always, so a record with a hash and no
/// inline text is legal — and printing nothing after the hash there left
/// a reader unable to tell "not inlined" from "this rig never prints
/// the bytes" (F-0140 read it the second way, F-0141 corrects it).
fn observed_text(rec: &Record) -> String {
    const CAP: usize = 400;
    let Some(text) = &rec.stdout_inline else {
        return match &rec.stdout_sha256 {
            Some(_) => "\n    observed stdout: not inline in the record (hash only; \
                        [proto.record.fields] inlines at most 4096 bytes)"
                .to_string(),
            None => {
                "\n    observed stdout: \"\" (no output: the record carries no hash)".to_string()
            }
        };
    };
    let shown: String = text
        .chars()
        .take(CAP)
        .flat_map(char::escape_default)
        .collect();
    let tail = if text.chars().count() > CAP {
        " …(truncated)"
    } else {
        ""
    };
    format!("\n    observed stdout: \"{shown}\"{tail}")
}

/// `observed_text` for a record that EXITED, and nothing otherwise: a
/// trap or a refusal has no stdout worth a line.
fn exit_text(rec: &Record) -> String {
    if matches!(rec.verdict, Verdict::Exit(_)) {
        observed_text(rec)
    } else {
        String::new()
    }
}

/// The red line for a cross-lane divergence (#51). Before, a `stdout`
/// divergence read "wolfc says exit(0), native says exit(0)": the one
/// class whose whole content is the bytes printed none of them, and the
/// JSONL beside it carried two hashes. Each lane's stdout now follows,
/// labelled, under every class where a lane exited.
fn divergence_line(test: &str, class: &str, a: &Record, b: &Record) -> String {
    let label = |r: &Record| {
        exit_text(r).replacen("observed stdout:", &format!("{} stdout:", r.impl_name), 1)
    };
    format!(
        "tests/{test}: DIVERGENCE ({class}) — {} says {}, {} says {} \
         (a finding for the upstream divergence log){}{}",
        a.impl_name,
        a.verdict,
        b.impl_name,
        b.verdict,
        label(a),
        label(b)
    )
}

fn diff_class(a: &Record, b: &Record) -> Option<&'static str> {
    let a_ub = matches!(a.verdict, Verdict::Ub(_));
    let b_ub = matches!(b.verdict, Verdict::Ub(_));
    if a_ub != b_ub {
        return Some("soundness-candidate");
    }
    if a.verdict != b.verdict {
        return Some("verdict");
    }
    if matches!(a.verdict, Verdict::Exit(_)) && a.stdout_sha256 != b.stdout_sha256 {
        return Some("stdout");
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rec(verdict: Verdict, sha: Option<&str>) -> Record {
        Record {
            impl_name: "t".into(),
            phase_reached: "run".into(),
            verdict,
            stdout_sha256: sha.map(str::to_string),
            stdout_inline: None,
            warnings: Vec::new(),
            unsupported_reason: None,
        }
    }

    #[test]
    fn shard_is_a_nonempty_ordered_subset_of_the_inventory() {
        let paths = ["a.lu".to_owned(), "b.lu".to_owned(), "c.lu".to_owned()];
        assert_eq!(
            assigned(&paths, "a.lu\r\nc.lu\r\n").unwrap(),
            vec!["a.lu", "c.lu"]
        );
        for bad in ["", "d.lu", "a.lu\na.lu", "c.lu\na.lu", "a.lu\n\nb.lu"] {
            assert!(assigned(&paths, bad).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn slowest_sorts_descending_and_states_the_ceiling_share() {
        let t = |ms: u64, w: &str| (Duration::from_millis(ms), w.to_string());
        let rows = [
            t(1_000, "tests/a.lu [lupin]"),
            t(61_500, "tests/b.lu [lupin]"),
            t(30_000, "tests/c.lu [native]"),
            t(30_000, "tests/b.lu [wolfc]"),
        ];
        let got = slowest(&rows, 3, Duration::from_secs(60));
        assert_eq!(
            got,
            [
                "   61.5s  102%  tests/b.lu [lupin]",
                "   30.0s   50%  tests/b.lu [wolfc]",
                "   30.0s   50%  tests/c.lu [native]",
            ]
        );
        assert!(slowest(&[], 8, Duration::from_secs(60)).is_empty());
    }
    #[test]
    fn mirror_lag_matches_only_that_static_refusal() {
        // The word's whole contract, both directions (wolf-std#27).
        // SATISFIED: the reference machine refuses statically with the
        // code the row names.
        assert!(mirror_lag_matches(
            &rec(Verdict::Fail("E0501".into()), None),
            "E0501"
        ));
        // RED — the mirror moved to a DIFFERENT grammar. A row that
        // silently accepted any code would stop naming which clause the
        // mirror is short of, which is the one thing the code is for.
        assert!(!mirror_lag_matches(
            &rec(Verdict::Fail("E0301".into()), None),
            "E0501"
        ));
        // RED — THE HEAL. This is the direction the word exists for:
        // the release that mirrors the grammar makes the row red on the
        // day it lands, so the flip to `run` is a deliberate commit.
        assert!(!mirror_lag_matches(&rec(Verdict::Exit(0), None), "E0501"));
        // RED — an honest refusal is `unsupported`, a different word
        // about a different thing (outside the modelled surface, not
        // short of a grammar).
        assert!(!mirror_lag_matches(
            &rec(Verdict::Unsupported, None),
            "E0501"
        ));
        assert!(!mirror_lag_matches(
            &rec(Verdict::Trap("div-zero".into()), None),
            "E0501"
        ));
    }

    #[test]
    fn classify_covers_the_matrix() {
        let run0 = Check::Run {
            exit: ExitExpect::Code(0),
            stdout: None,
        };
        assert_eq!(
            classify(&rec(Verdict::Unsupported, None), &run0).unwrap(),
            Achieved::Unsupported
        );
        assert_eq!(
            classify(&rec(Verdict::Fail("E1".into()), None), &run0).unwrap(),
            Achieved::Fail("E1".into())
        );
        assert_eq!(
            classify(&rec(Verdict::Exit(0), None), &run0).unwrap(),
            Achieved::Satisfies
        );
        assert!(classify(&rec(Verdict::Exit(1), None), &run0).is_err());
        let trap_any = Check::Run {
            exit: ExitExpect::Trap(None),
            stdout: None,
        };
        assert_eq!(
            classify(&rec(Verdict::Trap("bounds".into()), None), &trap_any).unwrap(),
            Achieved::Satisfies
        );
        let trap_kind = Check::Run {
            exit: ExitExpect::Trap(Some("overflow".into())),
            stdout: None,
        };
        assert!(classify(&rec(Verdict::Trap("bounds".into()), None), &trap_kind).is_err());
        let fail = Check::Fail("E0301".into());
        assert!(classify(&rec(Verdict::Fail("E9999".into()), None), &fail).is_err());
        assert_eq!(
            classify(&rec(Verdict::Fail("E0301".into()), None), &fail).unwrap(),
            Achieved::Satisfies
        );
    }

    fn inline(verdict: Verdict, sha: Option<&str>, text: Option<&str>) -> Record {
        Record {
            stdout_inline: text.map(str::to_string),
            ..rec(verdict, sha)
        }
    }

    #[test]
    fn a_stdout_mismatch_prints_the_bytes_or_says_why_it_cannot() {
        let want = Check::Run {
            exit: ExitExpect::Code(0),
            stdout: Some("seek: unseekable".into()),
        };
        let got = inline(Verdict::Exit(0), Some("8f63"), Some("seek: io\n"));
        let red = classify(&got, &want).unwrap_err();
        assert!(red.contains(r#"observed stdout: "seek: io\n""#), "{red}");
        // Hash present, text absent: legal past 4096 bytes, and SAID.
        let red = classify(&rec(Verdict::Exit(0), Some("8f63")), &want).unwrap_err();
        assert!(red.contains("not inline in the record (hash only"), "{red}");
        // No hash, no text: the program wrote nothing.
        let red = classify(&rec(Verdict::Exit(0), None), &want).unwrap_err();
        assert!(red.contains(r#"observed stdout: "" (no output"#), "{red}");
    }

    #[test]
    fn a_stdout_divergence_prints_both_lanes_bytes() {
        let a = Record {
            impl_name: "wolfc".into(),
            ..inline(Verdict::Exit(0), Some("aa"), Some("io\n"))
        };
        let b = Record {
            impl_name: "native".into(),
            ..inline(Verdict::Exit(0), Some("bb"), Some("unseekable\n"))
        };
        let line = divergence_line("fs/x.lu", "stdout", &a, &b);
        assert!(line.contains("DIVERGENCE (stdout)"), "{line}");
        assert!(line.contains(r#"wolfc stdout: "io\n""#), "{line}");
        assert!(line.contains(r#"native stdout: "unseekable\n""#), "{line}");
        // A trap has no stdout line.
        let t = Record {
            impl_name: "lupin".into(),
            ..rec(Verdict::Trap("bounds".into()), None)
        };
        let line = divergence_line("fs/x.lu", "verdict", &a, &t);
        assert!(!line.contains("lupin stdout"), "{line}");
    }

    #[test]
    fn exit_text_is_for_exits_only() {
        assert!(exit_text(&inline(Verdict::Exit(3), Some("aa"), Some("x"))).contains(r#""x""#));
        assert_eq!(exit_text(&rec(Verdict::Trap("bounds".into()), None)), "");
        assert_eq!(exit_text(&rec(Verdict::Unsupported, None)), "");
    }

    #[test]
    fn diff_classes_rank() {
        let e0 = || rec(Verdict::Exit(0), Some("aa"));
        assert_eq!(diff_class(&e0(), &e0()), None);
        assert_eq!(
            diff_class(&e0(), &rec(Verdict::Exit(0), Some("bb"))),
            Some("stdout")
        );
        assert_eq!(
            diff_class(&e0(), &rec(Verdict::Exit(1), Some("aa"))),
            Some("verdict")
        );
        assert_eq!(
            diff_class(&e0(), &rec(Verdict::Ub("mem.ub".into()), None)),
            Some("soundness-candidate")
        );
    }
}

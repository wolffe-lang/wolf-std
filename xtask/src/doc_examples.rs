//! `cargo xtask doc-examples` — the API-CONVENTIONS §4 extractor, live
//! from `39b2b37` on: every fenced ```wolf-doc-example``` block in the std
//! tree is executable, always. Each block becomes a staged entry file
//! importing the documented module (`use std.<dotted path>`, nested
//! modules included) and runs under both lanes.
//!
//! Line classification is §4's `3762a3c` amendment, implemented in
//! `is_assertion`/`validate_line`: a line carrying a relational operator
//! is an ASSERTION and becomes `if LINE { } else { return N }` (N = the
//! 1-based line index); every other line is a STATEMENT and passes
//! through verbatim (`let`/`var`, an assignment, a unit-returning
//! mutating call, a one-line `for`). A line that is neither is a hard
//! error, so a typo cannot become a silently unchecked statement.
//!
//! The doc-truth gate: lupin must reach `exit(0)` — a documented
//! example the reference machine cannot execute truthfully is a doc
//! bug, and an unrunnable example belongs in prose (§4). The compiler's
//! two rungs (checked and, from `49ac20a`, native) must reach `exit(0)` or
//! refuse honestly (`unsupported`); a static rejection (`fail(E…)`) is a
//! doc bug too. The one exception to the lupin half is the ledger's own
//! word, `mirror-lag` (`LUPIN_MIRROR_LAG`, wolf-std#37): an example the
//! reference machine has not been shown yet, refused with exactly the
//! named code or sentence, and red the day it runs. Keyed by the call it
//! names, so a module may hold lagging blocks and running ones at once.
//!
//! `39b2b37` left "fold examples into tests/ledger.toml" to `3762a3c`; `3762a3c`'s
//! answer, for the closeout to confirm: NO. The ledger's value is
//! recording a per-implementation *depth* that may legitimately be
//! shallow, while an example has exactly one legitimate depth on the
//! reference machine (`exit(0)`) — the gate here is already stricter
//! than any row could be, and duplicating 45 blocks into a file keyed by
//! `tests/` paths would add bookkeeping without adding truth. What DID
//! move into the ledger's spirit is the waiver list below: a wolfc
//! rejection is tolerated only when it names a filed finding.

use crate::bins::{self, Impl};
use crate::exec;
use crate::record::{self, Verdict};
use crate::repo_root;
use crate::stage;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

/// Waivers for wolfc rejections caused by FILED upstream bugs, not by
/// the example: (module, error code, finding). A waiver is loud in the
/// output and dies with the pin bump that fixes its finding.
/// Empty at the `7e8dc2a` pin, and that is the point: `3762a3c`'s one waiver
/// (`iter` / `E1001` / F-0005 — the pinned mem tier's List
/// reads-as-moves) died with the pin bump that closed wolf-lang#6, exactly
/// as the comment above it promised. A waiver is a debt with a name, not a
/// permanent allowance.
const WOLFC_WAIVERS: &[(&str, &str, &str)] = &[];

/// Modules whose lanes are honestly unequal, so an `unsupported` verdict
/// is acceptable on EVERY lane while the doc-truth rule is kept by a
/// stronger requirement instead: at least one lane must reach `exit(0)`,
/// so a documented example is still a program that ran somewhere.
///
/// The list is deliberately tiny and deliberately named by module rather
/// than by capability: a module lands here when its whole surface is
/// something an implementation may not have, never to excuse one
/// function.
///
/// Two reasons put a module here, and `b1a0473` added the second.
///
/// 1. **An OS CAPABILITY (I13) an implementation may honestly not have**
///    (`1750278`): `fs`, `io`, `net`, `time` (`Clock`), `env` (`env`) and — from
///    `f1f7c5a` — `process` (`Exec`). At the `f1f7c5a` pin lupin has the `time_*`
///    and `env_*` tiers and declines `fs`, `net`, `json` and the process
///    trio, each with a sentence in its refusal; the list stays as it is
///    because a lane an implementation may honestly not have is what the
///    entry records, not the lane it happens to have today.
/// 2. **A builtin tier only one rung has landed** (`b1a0473`): `x.json`
///    reaches no capability at all — the `json_*` family is the one PURE
///    builtin family, no I13 tag, no sandbox category — and its kernels
///    execute on the checked tier alone at wolf-lang `73ea338`, because the native mirror
///    and the interpreter's own are unwritten. `process` is in this class
///    too, from the other direction: the native rung refuses the trio by
///    name, so its examples run on the checked lane alone. The honesty this
///    list encodes is the same either way: the example ran somewhere, and
///    the lanes that refused said so.
///
/// #150 adds `poll`: its readiness-set operations are Exec, deliberately
/// refused by the reference machine. Pure constructor/constants still run;
/// every individual example must execute on at least one serving lane.
const CAPABILITY_MODULES: &[&str] = &[
    "fs", "io", "net", "time", "env", "process", "poll", "x.json",
];

/// The waiver `CAPABILITY_MODULES` must not become: ONE FUNCTION of an
/// otherwise equal-laned module whose tier a named implementation has not
/// got, keyed by the call the example makes so that no OTHER example in
/// the same module is excused by it.
///
/// `(module, the call that must appear in the example, the finding)`.
///
/// The distinction this keeps is the one the constant above states in its
/// own doc — a module lands in that list when its WHOLE surface is
/// something an implementation may not have, "never to excuse one
/// function". `std.bytes` is the counter-example that forced the second
/// mechanism: eight of its nine functions run on all three lanes, and
/// `to_str` cannot run under lupin 0.1.11 because that release has no
/// `str_from_utf8` (F-0075). Putting `bytes` in `CAPABILITY_MODULES`
/// would have excused every future `std.bytes` example the interpreter
/// ever refuses, which is exactly the masking the tiny-list rule exists
/// to prevent.
///
/// A waived block still has to RUN SOMEWHERE: the `exit(0)` requirement
/// below applies to it, so what a waiver buys is one dark lane and never
/// a documented example nothing executed. Like `WOLFC_WAIVERS`, an entry
/// here is a debt with a name — this one died at the lupin release that
/// resolved the primitive.
///
/// **EMPTY at the `1448604` pin, one change after it was added, and that is the
/// mechanism working rather than the mechanism being unnecessary.** The one
/// entry was `("bytes", "bytes.to_str", "F-0075 — lupin 0.1.11 has no
/// `str_from_utf8`")`; lupin 0.1.12 resolves the name, the example runs on
/// three lanes, and the waiver went out in the same commit as the
/// measurement. A waiver list that never empties is a list of excuses;
/// this one emptied on schedule, exactly as `WOLFC_WAIVERS` did at `7e8dc2a`.
///
/// **THREE ENTRIES at the `6550ed6` pin, one debt with one name shared by
/// all: lupin 0.1.15.** The char surface landed on the wolf lanes (`[type.char]`,
/// `[type.char]`) while lupin 0.1.14 had no `chars()` and no `char` —
/// the interpreter's char tier was lupin 0.1.15, running concurrently — so the
/// three char-surface examples ran on two lanes and were honestly
/// `unsupported` on the third. Each needle keyed the CALL whose refusal
/// was waived.
///
/// **EMPTY AGAIN at the `54764c1` pin, on schedule.** lupin 0.1.15 — the
/// lupin 0.1.15 scalar release — runs all three char-surface examples
/// (re-measured under `doc-examples` at the bump before the entries
/// left), so the `6550ed6` set died in the same commit as the measurement,
/// exactly as its own doc promised. That is the mechanism working a
/// second time (`aad9939` armed it, `1448604` emptied it, `6550ed6` re-armed it), and
/// the mechanism itself deliberately stays: a std surface will land on
/// the wolf lanes ahead of a lupin release again, and the next entry
/// costs a finding name, not plumbing.
/// **THREE ENTRIES at the `42a0a4a` pin, one debt with one name shared by
/// all: F-0110** — and this is the case the paragraph above predicted
/// in so many words ("a std surface will land on the wolf lanes ahead
/// of a lupin release again"). wolf-lang#240's builtins arrive in wolf-lang
/// v0.2.5 (`6ade878`); lupin 0.1.26, the newest release there is,
/// conforms to `982f857` = v0.2.4. So `net_listen_with`, `net_wait` and
/// `os_cpus` do not RESOLVE on the reference machine — it does not
/// decline them, it has never been shown them — and the three examples
/// that call them are honestly `unsupported` on that lane while running
/// on both wolf lanes. Each needle keys the CALL whose refusal is
/// waived, never a module: `std.net`'s other examples, and `listen_opts`
/// (which is pure std code and runs everywhere), stay gated on all
/// three lanes. Dies at the first lupin conforming past `6ade878`,
/// re-measured at that bump before the entries leave.
/// **EMPTIED A THIRD TIME at `fe997c1`**, and one release earlier than the
/// letter above predicted. lupin **0.1.27** (lupin 0.1.27, "the cores in the
/// mirror") conforms AT `6ade878`, not past it — and that is enough,
/// because `6ade878` IS v0.2.5, the release wolf-lang#240's builtins land in.
/// The letter was a proxy for the condition that actually mattered
/// (has the reference machine been SHOWN these calls), and re-measuring
/// beat re-reading it: all three needles reach `exit(0)` under lupin
/// 0.1.27, so all three entries leave. The mechanism stays, for the
/// fourth time — and this time it leaves a GATE behind it as well
/// (`waiver_fired` above), because nothing here could ever have noticed
/// that a waiver had gone inert.
const LUPIN_TIER_WAIVERS: &[(&str, &str, &str)] = &[];

/// **The ledger's `mirror-lag` word, for examples** (#40, wolf-std#37).
///
/// `tests/ledger.toml` has spelled "the reference machine is short of a
/// clause the compiler lanes run" as `mirror-lag(E…)` since #33
/// (F-0121, wolf-std#27). This extractor had no such word, so a module
/// the mirror refuses could not fence an example at all: the capability
/// list is per-module-FOREVER, the tier waiver is per-CALL-per-finding,
/// and a whole module the mirror has not caught up to — with a date on
/// it — is neither. `std.range` is the case that forced it: its four
/// examples run on both compiler rungs at wolf 0.2.14 and were prose for
/// one release because lupin 0.1.36 (mirroring v0.2.12) declines
/// `[type.range.accessor]` by name.
///
/// `(module, the refusal, the issue)`. The refusal is either a CODE
/// (`E0301`) — the lane must answer exactly `fail(<code>)`, the ledger
/// word's own contract — or a by-name SENTENCE, which the lane must
/// answer as `unsupported` carrying that text in its record's
/// `x-unsupported` field. The second form is the one the ledger spells
/// `unsupported` (a whole-program decline is not a diagnostic), but an
/// example has exactly one legitimate depth on the reference machine, so
/// here the SENTENCE is what makes the refusal a posture rather than
/// drift (F-0081's lesson).
///
/// **Gated the way the ledger's word is gated, in both directions:**
/// - a block in the module whose lupin lane answers ANYTHING ELSE — a
///   heal to `exit(0)` included — is RED, so the fences come back
///   running on three lanes the day the mirror release lands, and the
///   entry leaves in that commit;
/// - an entry no block fired against is RED (stale), the `waiver_fired`
///   gate's rule (wolf-lang#177);
/// - a mirror-lagged block must still reach `exit(0)` on a compiler
///   lane — the word is "the compilers RUN this", never "nobody did".
///
/// `(module, the call that must appear in the block, the refusal, the
/// issue)`. Keyed by the CALL, not by the module alone, for the reason
/// `LUPIN_TIER_WAIVERS` is: a module is not all one lane. #40 wrote
/// these per module, which was true while every `std.range` block went
/// through an accessor; #43's `range.collect` is a `std.range` block
/// that names no accessor and RUNS on the reference machine, and a
/// module-keyed entry called that "the mirror moved" — the gate firing
/// correctly on a key too coarse to say what it meant. One entry per
/// example keeps the promise this word exists to make: each dies on the
/// release that runs ITS block, and no sibling block is excused with it.
pub(crate) const LUPIN_MIRROR_LAG: &[(&str, &str, &str, &str)] = &[
    // EMPTY at #45. The four `std.range` accessor entries #40 wrote and
    // #43 re-keyed per call are RETIRED here: lupin 0.1.37 mirrors
    // `[type.range.accessor]`, so `range.is_empty(`, `range.contains(`,
    // `range.len(` and `range.clamp_to(` all reach `exit(0)` on the
    // reference lane and every one of the four reported "never fired —
    // the entry asserts a lag that does not happen". Retired WITH the
    // flip, which is wolf-lang#177's lesson and the reason the gate
    // refuses a waiver that has stopped being true.
    //
    // #78 (wolf 0.2.33 / lupin 0.1.54) wrote two entries, one debt with
    // one name, wolf-interp#261: wolf-lang#789's `os_signal_ignore_one` and
    // `os_signal_default_one` arrived in wolf 0.2.33 and lupin 0.1.54 had
    // never been shown them, so `std.signal`'s `ignore_one` and
    // `reset_one` examples ran on both compiler rungs and were refused by
    // name on the reference lane. #83 (lupin 0.1.55) RETIRES both, in
    // the commit that lets the two blocks run on three lanes: wolf-interp#264
    // resolves the calls and answers the sending shape both examples ask
    // (`kill()`, two meanings: `invalid`), so each reaches `exit(0)` on
    // lupin and the gate said "the mirror moved" at `signal.lu:272` and
    // `:297` and "never fired" for both entries (r39's `std-r39.log`, and
    // #83's own run beside the published 0.1.55). EMPTY again, as at
    // #45.
    //
    // #96 (wolf 0.2.35 / lupin 0.1.56): two entries, one debt with one
    // name, wolf-interp#277. wolf-lang#847's `os_name` and `os_arch` arrive in wolf
    // 0.2.35 and lupin 0.1.56 has never been shown them, so `std.os`'s
    // `name` and `arch` examples run on both compiler rungs and are refused
    // by name on the reference lane. `std.os` is not a capability module
    // (its `cpus` example runs on lupin), so the entries are keyed by the
    // call and the module's other example stays gated on three lanes. Both
    // go red the day the pinned lupin runs them, and leave in that commit.
    //
    // #143 (wolf 0.2.39 / lupin 0.1.61) RETIRES both, in the commit that
    // flips `os/host_rows`: lupin resolves `os_name` and `os_arch` from
    // 0.1.59 (wolf-interp#277), the gate said "the mirror moved" at
    // `os.lu:101` and `:121` and "never fired" for both entries
    // (wolf-std#125, measured again at this pin), and the two examples run
    // on three lanes. EMPTY again, as at #45 and #83.
];

/// Does the reference lane's answer hold a mirror-lag entry's refusal?
/// A code demands exactly that `fail(…)`; a sentence demands
/// `unsupported` naming it. Everything else — the heal, a different
/// code, a different sentence, a code where a sentence was written — is
/// the mirror having moved.
fn mirror_lag_holds(refusal: &str, verdict: &Verdict, reason: Option<&str>) -> bool {
    if crate::ledger::valid_code(refusal) {
        matches!(verdict, Verdict::Fail(code) if code == refusal)
    } else {
        matches!(verdict, Verdict::Unsupported) && reason.is_some_and(|r| r.contains(refusal))
    }
}

pub(crate) struct Block {
    /// Dotted std module path, without the `std.` head (`cmp`,
    /// `x.deque_int`, …). The bound name is its last segment.
    pub(crate) module: String,
    /// Source file and 1-based line of the opening fence, for messages.
    origin: String,
    /// The example lines, fence markers stripped.
    lines: Vec<String>,
}

impl Block {
    /// Does this block write `needle` anywhere? The key both waiver
    /// lists use to name one example instead of a whole module.
    pub(crate) fn mentions(&self, needle: &str) -> bool {
        self.lines.iter().any(|l| l.contains(needle))
    }
}

pub fn doc_examples() -> Result<(), String> {
    let repo = repo_root();
    let blocks = collect_blocks(&repo.join("std"))?;
    if blocks.is_empty() {
        println!("doc-examples: no wolf-doc-example blocks in std/");
        return Ok(());
    }
    let native_rt = bins::native_rt(&repo);
    let mut lanes = Vec::new();
    for imp in bins::LANES {
        if imp == Impl::Native && native_rt.is_none() {
            println!(
                "SKIP: {} — doc-example native lane dark",
                bins::native_rt_absence(&repo)
            );
            continue;
        }
        match bins::resolve(imp, &repo) {
            Some(r) => lanes.push((imp, r.path)),
            None => println!(
                "SKIP: no {} — doc-example lane dark (same acquisition story as std-test)",
                imp.name()
            ),
        }
    }
    let ceiling = Duration::from_secs(exec::timeout_secs());
    let mut reds: Vec<String> = Vec::new();
    // wolf-lang#177's lesson, mechanized on this side too (lupin 0.1.27 built the
    // same gate for `differ::retired_waivers`): a waiver that outlives
    // its refusal is a HOLE exactly where a gate used to be. Nothing
    // below can notice on its own — `tier_waived` fires only on
    // `Unsupported`, so a lane that starts RUNNING makes the entry
    // silently inert while the list goes on asserting a refusal that no
    // longer happens. Both times this list emptied (`1448604`, `54764c1`) a HUMAN
    // noticed at a bump; `fe997c1` is the third and it is a gate instead.
    let mut waiver_fired = vec![false; LUPIN_TIER_WAIVERS.len()];
    let mut lag_fired = vec![false; LUPIN_MIRROR_LAG.len()];
    let mut lag_ledger: Vec<String> = Vec::new();
    for (k, b) in blocks.iter().enumerate() {
        for line in &b.lines {
            validate_line(line, &b.origin)?;
        }
        let entry_src = render_entry(b);
        let scratch = repo
            .join("target/stage")
            .join(format!("doc-example__{}_{k}", b.module));
        std::fs::create_dir_all(&scratch).map_err(|e| format!("doc-examples: mkdir: {e}"))?;
        let entry_path = scratch.join("example.lu");
        std::fs::write(&entry_path, &entry_src).map_err(|e| format!("doc-examples: write: {e}"))?;
        let staged_root = scratch.join("pkg");
        let staged = stage::stage_test(&entry_path, &repo.join("std"), &staged_root)?;
        let capability = CAPABILITY_MODULES.contains(&b.module.as_str());
        let tier_waiver = LUPIN_TIER_WAIVERS
            .iter()
            .find(|(m, needle, _)| *m == b.module && b.lines.iter().any(|l| l.contains(needle)));
        let mirror_lag = LUPIN_MIRROR_LAG
            .iter()
            .position(|(m, needle, _, _)| *m == b.module && b.mentions(needle));
        let mut any_ran = false;
        let mut tier_waived_here = false;
        for (imp, bin) in &lanes {
            let (verdict, warnings, reason) = run_lane(*imp, bin, &staged, ceiling)?;
            if !warnings.is_empty() {
                reds.push(format!(
                    "{} [{}]: {} warning(s) — this rig denies warnings \
                     (F-0046/F-0053):\n    {}",
                    b.origin,
                    imp.ledger_name(),
                    warnings.len(),
                    warnings.join("\n    ")
                ));
            }
            let compiler_lane = matches!(imp, Impl::Wolf | Impl::Native);
            let waived = matches!(&verdict, Verdict::Fail(code)
                if compiler_lane
                    && WOLFC_WAIVERS
                        .iter()
                        .any(|(m, c, _)| *m == b.module && c == code));
            if matches!(&verdict, Verdict::Exit(0)) {
                any_ran = true;
            }
            if let (Some(i), Impl::Lupin) = (mirror_lag, imp) {
                let (m, _needle, refusal, issue) = LUPIN_MIRROR_LAG[i];
                if mirror_lag_holds(refusal, &verdict, reason.as_deref()) {
                    lag_fired[i] = true;
                    lag_ledger.push(format!(
                        "mirror-lag(lupin): {} — refused `{refusal}` ({issue}); \
                         red the day the mirror runs it",
                        b.origin
                    ));
                    println!(
                        "doc-example {} [lupin]: {verdict} (MIRROR-LAG: {m}, {issue})",
                        b.origin
                    );
                } else {
                    println!("doc-example {} [lupin]: {verdict} (MIRROR MOVED)", b.origin);
                    reds.push(format!(
                        "{} [lupin]: LUPIN_MIRROR_LAG[{i}] says `{refusal}` ({issue}), \
                         observed `{verdict}`{} — the mirror moved (a heal, or a \
                         different refusal); re-measure, and retire the entry in the \
                         commit that lets this block run on three lanes",
                        b.origin,
                        reason
                            .as_deref()
                            .map(|r| format!(" (\"{r}\")"))
                            .unwrap_or_default()
                    ));
                }
                continue;
            }
            let tier_waived = tier_waiver.is_some()
                && matches!(imp, Impl::Lupin)
                && matches!(&verdict, Verdict::Unsupported);
            if tier_waived {
                tier_waived_here = true;
                if let Some(i) = tier_waiver
                    .and_then(|w| LUPIN_TIER_WAIVERS.iter().position(|e| std::ptr::eq(e, w)))
                {
                    waiver_fired[i] = true;
                }
            }
            let ok = waived
                || tier_waived
                || matches!(&verdict, Verdict::Exit(0))
                || ((compiler_lane || capability) && matches!(&verdict, Verdict::Unsupported));
            let tag = if tier_waived {
                let (_, _, finding) = tier_waiver.expect("matched above");
                format!("WAIVED: one function's tier, {finding}")
            } else if waived {
                let (_, _, finding) = WOLFC_WAIVERS
                    .iter()
                    .find(|(m, _, _)| *m == b.module)
                    .expect("matched above");
                format!("WAIVED: upstream {finding}, not a doc bug")
            } else if ok {
                "ok".to_string()
            } else {
                "DOC BUG".to_string()
            };
            println!(
                "doc-example {} [{}]: {} ({})",
                b.origin,
                imp.ledger_name(),
                verdict,
                tag
            );
            if !ok {
                reds.push(format!(
                    "{} [{}]: {} — examples are executable, always (§4); \
                     move it to prose or fix the doc",
                    b.origin,
                    imp.ledger_name(),
                    verdict
                ));
            }
        }
        // The doc-truth rule for a capability module: no lane is REQUIRED
        // to have the capability, but the example must have run somewhere,
        // or it is documentation nothing checks.
        if capability && !any_ran && !lanes.is_empty() {
            reds.push(format!(
                "{}: no lane reached exit(0) — a capability module's example still has to \
                 run somewhere (§4)",
                b.origin
            ));
        }
        // The same floor for a tier waiver, and it is the whole price of
        // the mechanism: a waived lane is a lane that refused, never a
        // block nothing executed.
        if tier_waived_here && !any_ran {
            reds.push(format!(
                "{}: no lane reached exit(0) — a tier-waived example still has to run \
                 somewhere (§4)",
                b.origin
            ));
        }
        // And for a mirror-lagged block: the word says the COMPILERS run
        // it, so one of them must have (lupin cannot be the one — its
        // lane is the refusal).
        if mirror_lag.is_some() && !any_ran && !lanes.is_empty() {
            reds.push(format!(
                "{}: no lane reached exit(0) — a mirror-lagged example is one the compiler \
                 lanes RUN (§4, wolf-std#37)",
                b.origin
            ));
        }
    }
    // Only meaningful when the lupin lane actually ran: with no binary
    // there is nothing a waiver could have fired against.
    if lanes.iter().any(|(imp, _)| matches!(imp, Impl::Lupin)) {
        for (i, fired) in waiver_fired.iter().enumerate() {
            if !*fired {
                let (m, needle, finding) = LUPIN_TIER_WAIVERS[i];
                reds.push(format!(
                    "LUPIN_TIER_WAIVERS[{i}] ({m}: `{needle}`, {finding}) never fired — the \
                     reference machine no longer refuses that call, so the entry asserts a \
                     refusal that does not happen. RETIRE IT in the same commit as the bump \
                     that healed it (wolf-lang#177's lesson)."
                ));
            }
        }
    }
    // The stale direction for the mirror-lag word, only meaningful when
    // the reference lane ran at all.
    if lanes.iter().any(|(imp, _)| matches!(imp, Impl::Lupin)) {
        for (i, fired) in lag_fired.iter().enumerate() {
            if !*fired {
                let (m, needle, refusal, issue) = LUPIN_MIRROR_LAG[i];
                reds.push(format!(
                    "LUPIN_MIRROR_LAG[{i}] ({m}: `{needle}`, `{refusal}`, {issue}) never fired — no \
                     `std.{m}` block was refused that way on the reference lane, so the \
                     entry asserts a lag that does not happen. RETIRE IT with the flip \
                     (wolf-lang#177's lesson)."
                ));
            }
        }
    }
    // Louder than an `ok`, like the ledger's mirror-lag rows.
    for line in &lag_ledger {
        println!("{line}");
    }
    if reds.is_empty() {
        println!("doc-examples: {} block(s), GREEN", blocks.len());
        Ok(())
    } else {
        Err(reds.join("\n"))
    }
}

fn run_lane(
    imp: Impl,
    bin: &Path,
    staged: &stage::Staged,
    ceiling: Duration,
) -> Result<(Verdict, Vec<String>, Option<String>), String> {
    let mut cmd = Command::new(bin);
    // The staged package root is the working directory (`1750278`), so an
    // os-facing example writes its scratch files there and nowhere else.
    cmd.current_dir(&staged.root);
    cmd.arg("conform-run");
    if imp == Impl::Wolf {
        cmd.arg("--checked");
    }
    if imp == Impl::Native {
        cmd.arg("--native");
    }
    cmd.arg("--std-root").arg(staged.std_root.as_os_str());
    cmd.arg(staged.entry.as_os_str());
    cmd.arg("--json");
    let got = exec::run(cmd, ceiling)?;
    if got.timed_out {
        return Err(format!(
            "doc-examples: timed out after {}s",
            ceiling.as_secs()
        ));
    }
    if got.status != Some(0) {
        return Err(format!(
            "doc-examples: tool error (exit {:?}): {}",
            got.status,
            got.stderr.trim()
        ));
    }
    let rec = record::parse(&got.stdout, imp.ledger_name())?;
    // The verdict AND the warnings: the gate applies to documentation too
    // (`d132ce6`), and a warning is reported like any other doc bug — collected,
    // named, and never allowed to stop the sweep, so one bad example does
    // not hide the next one. See `runner`'s gate and F-0046/F-0053.
    Ok((rec.verdict, rec.warnings, rec.unsupported_reason))
}

/// Relational operators an assertion line must carry (§4 amendment,
/// `3762a3c`): an example line is an ASSERTION when it relates two
/// expressions, and a STATEMENT otherwise. Without the rule a
/// unit-returning call (`list.push(mut xs, 1)`) could not appear in an
/// example at all, and a bare predicate call would silently stop being
/// checked — so `is_empty(xs) == true` is how a predicate is asserted.
const RELATIONS: &[&str] = &["==", "!=", "<=", ">=", "<", ">"];

fn is_assertion(line: &str) -> bool {
    let bare = mask_strings(line);
    RELATIONS.iter().any(|op| bare.contains(op))
}

/// The line with every string literal's CONTENTS blanked out, so that an
/// operator inside a literal cannot decide the line's kind. `77bb253` found
/// this the hard way: `let bad = base64.decode("T!==") else List[int]()`
/// is a statement whose payload contains `!=`, and classifying it as an
/// assertion wrapped a `let` in an `if` (E0201). Escapes are honoured so
/// that a `\"` inside a literal does not end it early.
fn mask_strings(line: &str) -> String {
    let mut out = String::with_capacity(line.len());
    let mut in_string = false;
    let mut escaped = false;
    for c in line.chars() {
        if in_string {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == '"' {
                in_string = false;
                out.push(c);
                continue;
            }
            out.push(' ');
        } else {
            if c == '"' {
                in_string = true;
            }
            out.push(c);
        }
    }
    out
}

fn render_entry(b: &Block) -> String {
    let mut out = String::new();
    out.push_str("//! check: run(exit=0)\n//! phase: run\n//!\n");
    out.push_str(&format!(
        "//! GENERATED from {} — the §4 extractor; do not edit.\n\n",
        b.origin
    ));
    out.push_str(&format!("use std.{}\n\nfn main() -> !int {{\n", b.module));
    for (i, line) in b.lines.iter().enumerate() {
        let l = line.trim();
        if is_assertion(l) {
            out.push_str(&format!("    if {l} {{ }} else {{ return {} }}\n", i + 1));
        } else {
            // Statements pass through verbatim: `let`/`var` bindings, a
            // mutating call, a one-line `for`. Every line is real wolf
            // either way — the extractor never rewrites what a reader
            // sees (§4's doc-truth rule).
            out.push_str(&format!("    {l}\n"));
        }
    }
    out.push_str("    0\n}\n");
    out
}

/// Reject an example line that is neither an assertion nor a plausible
/// statement — the shape most likely to be a typo that would otherwise
/// pass through and be silently unchecked.
fn validate_line(line: &str, origin: &str) -> Result<(), String> {
    let l = line.trim();
    if l.is_empty() {
        return Err(format!("{origin}: blank line in a wolf-doc-example"));
    }
    if is_assertion(l) {
        return Ok(());
    }
    let statement = l.starts_with("let ")
        || l.starts_with("var ")
        || l.starts_with("for ")
        // an assignment (`m["k"] = 1`, `d.head = 0`) — ` = ` cannot be a
        // relation, which `is_assertion` has already ruled out
        || l.contains(" = ")
        || l.ends_with(')')
        // a propagating call (`fs.write_text(p, t)?`) — the whole shape of
        // an os-facing statement (`1750278`): the operation returns a row, the
        // example's generated `main` is `-> !int`, and `?` is how a
        // statement that can fail is written honestly. Without this a
        // fallible statement could only be spelled with an `else`, which
        // would document handling the caller never wrote.
        || l.ends_with('?')
        || l.ends_with('}');
    if statement {
        Ok(())
    } else {
        Err(format!(
            "{origin}: `{l}` is neither an assertion (it relates nothing) nor a \
             statement — a predicate is asserted as `p(x) == true` (§4)"
        ))
    }
}

/// Walk the whole std tree — nested modules included (`std/x/deque_int`
/// is the module `x.deque_int`, imported as `use std.x.deque_int` and
/// bound to its last segment).
pub(crate) fn collect_blocks(std_root: &Path) -> Result<Vec<Block>, String> {
    let mut blocks = Vec::new();
    walk_modules(std_root, &[], &mut blocks)?;
    Ok(blocks)
}

fn walk_modules(dir: &Path, path: &[String], blocks: &mut Vec<Block>) -> Result<(), String> {
    let mut entries: Vec<PathBuf> = std::fs::read_dir(dir)
        .map_err(|e| format!("read {}: {e}", stage::show(dir)))?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .collect();
    entries.sort();
    let module = path.join(".");
    for p in &entries {
        if p.is_dir() {
            let mut child = path.to_vec();
            child.push(
                p.file_name()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .to_string(),
            );
            walk_modules(p, &child, blocks)?;
        } else if p.extension().and_then(|e| e.to_str()) == Some("lu") {
            let text =
                std::fs::read_to_string(p).map_err(|e| format!("{}: {e}", stage::show(p)))?;
            blocks.extend(scan_file(&module, p, &text)?);
        }
    }
    Ok(())
}

fn scan_file(module: &str, path: &Path, text: &str) -> Result<Vec<Block>, String> {
    let mut blocks = Vec::new();
    let mut current: Option<Block> = None;
    for (n, raw) in text.lines().enumerate() {
        let line = raw.trim_start();
        let Some(doc) = line
            .strip_prefix("/// ")
            .or_else(|| line.strip_prefix("///"))
        else {
            if let Some(b) = current.take() {
                return Err(format!(
                    "{}: wolf-doc-example fence opened at {} never closes",
                    stage::show(path),
                    b.origin
                ));
            }
            continue;
        };
        let doc = doc.trim_end();
        match current.as_mut() {
            None => {
                if doc.trim() == "```wolf-doc-example" {
                    current = Some(Block {
                        module: module.to_string(),
                        origin: format!("{}:{}", stage::show(path), n + 1),
                        lines: Vec::new(),
                    });
                }
            }
            Some(b) => {
                if doc.trim() == "```" {
                    blocks.push(current.take().expect("checked"));
                } else {
                    b.lines.push(doc.to_string());
                }
            }
        }
    }
    if let Some(b) = current {
        return Err(format!(
            "{}: wolf-doc-example fence opened at {} never closes",
            stage::show(path),
            b.origin
        ));
    }
    Ok(blocks)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scans_and_renders() {
        let src = "/// docs\n/// ```wolf-doc-example\n/// var it = iter.range_iter(1, 2)\n/// (iter.range_next(mut it) else 0 - 1) == 1\n/// ```\npub fn x() {}\n";
        let blocks = scan_file("iter", Path::new("std/iter/iter.lu"), src).unwrap();
        assert_eq!(blocks.len(), 1);
        assert_eq!(blocks[0].lines.len(), 2);
        let entry = render_entry(&blocks[0]);
        assert!(entry.contains("use std.iter\n"), "{entry}");
        assert!(entry.contains("    var it = iter.range_iter(1, 2)\n"));
        assert!(
            entry.contains(
                "    if (iter.range_next(mut it) else 0 - 1) == 1 { } else { return 2 }\n"
            ),
            "{entry}"
        );
    }

    #[test]
    fn statements_pass_through_and_assertions_wrap() {
        let src = "/// ```wolf-doc-example\n/// var xs = List[int]()\n/// list.push(mut xs, 1)\n/// for x in xs { }\n/// list.len(xs) == 1\n/// ```\npub fn x() {}\n";
        let blocks = scan_file("list", Path::new("std/list/list.lu"), src).unwrap();
        let entry = render_entry(&blocks[0]);
        assert!(entry.contains("    list.push(mut xs, 1)\n"), "{entry}");
        assert!(entry.contains("    for x in xs { }\n"), "{entry}");
        assert!(
            entry.contains("    if list.len(xs) == 1 { } else { return 4 }\n"),
            "{entry}"
        );
        // A bare predicate is not an assertion — §4 wants `== true`.
        assert!(validate_line("list.is_empty(xs)", "t").is_ok(), "a call");
        assert!(validate_line("list.is_empty xs", "t").is_err(), "typo");
        assert!(validate_line("list.is_empty(xs) == true", "t").is_ok());
        assert!(validate_line("m[\"a\"] = 1", "t").is_ok(), "assignment");
    }

    #[test]
    fn a_propagating_statement_is_a_statement() {
        // `1750278`: the os-facing statement shape. `?` ends the line, the
        // generated `main` is `-> !int`, and the example documents the
        // propagation the caller actually writes.
        assert!(validate_line("fs.write_text(\"a.tmp\", \"x\")?", "t").is_ok());
        assert!(!is_assertion("fs.write_text(\"a.tmp\", \"x\")?"));
        // Still a typo, still rejected.
        assert!(validate_line("fs write_text", "t").is_err());
    }

    #[test]
    fn capability_modules_are_the_unequal_lane_facades() {
        // The list is a review surface: it must stay tiny, and a module
        // joins it only when a lane can honestly refuse ANY of its
        // examples. `net` joined in `6338fec` (its two address helpers are pure,
        // but the seven socket functions can be refused); `time` and `env`
        // joined in `b1a0473` for the same reason at the `Clock` and `env`
        // tiers; `x.json` joined in `b1a0473` for a DIFFERENT reason, which is
        // why the constant's doc names two — it reaches no capability at
        // all and its builtin tier has one rung. `process` joined in `f1f7c5a`
        // for BOTH reasons at once: `Exec` is a capability an
        // implementation may decline entirely (lupin does, by design) and
        // the trio's native rung is unwritten, so its examples run on the
        // checked lane alone. #150 adds poll: its owned descriptor wait
        // is an Exec capability, deliberately refused by the interpreter.
        // Constants and the pure constructor still execute; every block
        // retains the requirement that at least one lane actually runs it.
        assert_eq!(
            CAPABILITY_MODULES,
            &["fs", "io", "net", "time", "env", "process", "poll", "x.json"]
        );
    }

    #[test]
    fn a_tier_waiver_names_one_call_and_not_a_module() {
        // `aad9939` added the mechanism with one entry; `1448604` emptied it, because
        // lupin 0.1.12 resolves `str_from_utf8` (F-0075 closed). `6550ed6`
        // re-armed it with the three char-surface examples (the wolf lanes
        // ran `[type.char]`'s char, lupin's char tier was lupin 0.1.15); `54764c1` emptied it
        // again, because lupin 0.1.15 — the lupin 0.1.15 release — runs all three
        // (re-measured at the bump). The test keeps BOTH halves: the list
        // is empty now, and the matcher it is read through still keys on
        // the CALL rather than on the module, so the next entry cannot
        // quietly excuse a whole module. Every entry must name its debt,
        // and no needle may be so broad it excuses a whole module.
        for (m, needle, finding) in LUPIN_TIER_WAIVERS {
            assert!(
                finding.contains("is26") || finding.contains("F-0"),
                "a tier waiver is a debt with a name ({m}: {needle})"
            );
            assert!(
                !needle.is_empty() && *needle != "std." && needle.len() >= 6,
                "a needle keys a CALL, never a module ({m}: {needle})"
            );
        }
        // `42a0a4a` RE-ARMED the list for the third time, with the case the
        // constant's own doc predicted: three calls, one finding name
        // (F-0110), a release-ordering debt rather than a semantic one.
        // `fe997c1` EMPTIED it again at lupin 0.1.27, measured before the
        // entries left (all three needles reach exit(0) there). The
        // invariants above bind every FUTURE entry — each names a
        // finding, each needle keys a CALL — and they are the half of
        // this test that must never be deleted, because the list is
        // empty far more often than it is armed.
        assert!(LUPIN_TIER_WAIVERS.is_empty());
        let waived = |module: &str, line: &str| {
            LUPIN_TIER_WAIVERS
                .iter()
                .any(|(m, needle, _)| *m == module && line.contains(needle))
        };
        assert!(!waived("bytes", "(bytes.to_str(b) else \"?\") == \"wolf\""));
        assert!(!waived("str", "str.len(\"wolf\") == 4"));
        let sample: &[(&str, &str, &str)] = &[("bytes", "bytes.to_str", "F-0000")];
        let matches = |module: &str, line: &str| {
            sample
                .iter()
                .any(|(m, needle, _)| *m == module && line.contains(needle))
        };
        assert!(matches("bytes", "(bytes.to_str(b) else \"?\") == \"wolf\""));
        assert!(!matches(
            "bytes",
            "bytes.is_utf8(bytes.from_str(\"x\")) == true"
        ));
    }

    #[test]
    fn mirror_lag_holds_only_that_refusal_in_both_directions() {
        // wolf-std#37: the ledger word's contract, carried over.
        let by_name = "a range has no member `start`";
        // HOLDS: the by-name decline, with its sentence.
        assert!(mirror_lag_holds(
            by_name,
            &Verdict::Unsupported,
            Some("a range has no member `start`")
        ));
        // RED — THE HEAL, the direction the word exists for.
        assert!(!mirror_lag_holds(by_name, &Verdict::Exit(0), None));
        // RED — a different decline is drift, not this posture (F-0081).
        assert!(!mirror_lag_holds(
            by_name,
            &Verdict::Unsupported,
            Some("`fs_read_dir` does not resolve")
        ));
        // RED — an `unsupported` naming nothing cannot be told from drift.
        assert!(!mirror_lag_holds(by_name, &Verdict::Unsupported, None));
        // RED — a static refusal where a by-name one was written.
        assert!(!mirror_lag_holds(
            by_name,
            &Verdict::Fail("E0301".into()),
            None
        ));
        // A CODE demands exactly that code, and nothing else.
        assert!(mirror_lag_holds(
            "E0201",
            &Verdict::Fail("E0201".into()),
            None
        ));
        assert!(!mirror_lag_holds(
            "E0201",
            &Verdict::Fail("E0301".into()),
            None
        ));
        assert!(!mirror_lag_holds("E0201", &Verdict::Exit(0), None));
        assert!(!mirror_lag_holds(
            "E0201",
            &Verdict::Unsupported,
            Some("E0201")
        ));
        // A trap is the program RUNNING; never a lag.
        assert!(!mirror_lag_holds(
            by_name,
            &Verdict::Trap("overflow".into()),
            None
        ));
    }

    #[test]
    fn a_mirror_lag_entry_names_a_module_a_refusal_and_an_issue() {
        for (m, needle, refusal, issue) in LUPIN_MIRROR_LAG {
            assert!(
                needle.starts_with(&format!("{m}.")) && needle.ends_with('('),
                "{m}: a mirror-lag entry names ONE call of its own module, so it \
                 cannot excuse a sibling block (`{needle}`)"
            );
            assert!(
                !CAPABILITY_MODULES.contains(m),
                "{m}: a capability module already accepts `unsupported` forever; a mirror \
                 lag there would be a second, weaker excuse"
            );
            assert!(
                crate::ledger::valid_code(refusal) || refusal.len() >= 12,
                "{m}: the refusal is a code or a whole sentence, never a fragment \
                 broad enough to match any decline (`{refusal}`)"
            );
            assert!(
                issue.starts_with("wolf-std#")
                    || issue.starts_with("wolf-interp#")
                    || issue.starts_with("wolf-lang#"),
                "{m}: a mirror lag is a debt with an issue (`{issue}`)"
            );
        }
    }

    #[test]
    fn unclosed_fence_is_an_error() {
        let src = "/// ```wolf-doc-example\n/// 1 == 1\nfn x() {}\n";
        assert!(scan_file("m", Path::new("f.lu"), src).is_err());
    }
}

#[cfg(test)]
mod classifier_tests {
    use super::{is_assertion, mask_strings};

    #[test]
    fn a_relation_inside_a_string_literal_does_not_make_an_assertion() {
        // `77bb253`'s base64 example: a STATEMENT whose payload carries `!=`.
        let line = r#"let bad = base64.decode("T!==") else List[int]()"#;
        assert!(!is_assertion(line));
        // The real relation, outside any literal, still decides.
        assert!(is_assertion(r#"base64.encode(b) == "TQ==""#));
        assert!(is_assertion("fmt.to_str(3) == \"3\""));
        assert!(is_assertion("math.int_max() > 0"));
        assert!(!is_assertion("(mut xs).push(1)"));
    }

    #[test]
    fn masking_keeps_structure_and_honours_escapes() {
        assert_eq!(mask_strings(r#"f("a==b") == 1"#), r#"f("    ") == 1"#);
        // An escaped quote does not end the literal early, so the `<`
        // after it is still inside.
        assert_eq!(mask_strings(r#"f("a\"<b")"#), r#"f("     ")"#);
        assert_eq!(mask_strings("no strings here"), "no strings here");
    }
}

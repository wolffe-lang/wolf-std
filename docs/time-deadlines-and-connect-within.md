# An operation's end in std.time, and a dial with a budget in std.net

Footprint: module (`std/time/time.lu`, `std/net/net.lu`, five new rows, their ledger entries)

A client that promises a whole-operation timeout needs one end time that every step spends, and a dial that gives
up. At wolf 0.2.41 std has neither: `std.time` documents that it ships no deadline, and `std.net.connect` waits as
long as the host's own connect does. The runtime already has the bounded dial (`net_connect_within`,
`[os.net.connect.within]`, in 0.2.41), so its wrapper (wolf-std#161) and the end-time helpers need no new release.

The prediction was committed first, at `df08de6` (`docs/time-deadlines-and-connect-within-prediction.md`).

## The surface

```text
std.time:
pub fn deadline_after(within: Duration) -> Instant ! {invalid}
pub fn remaining(until: Instant) -> Duration
pub fn is_expired(until: Instant) -> bool

std.net:
pub fn connect_within(addr: str, within: time.Duration) -> Socket ! {invalid, refused, timeout, io}
```

Decisions, each as implemented:

- The end is an `Instant`, made once by `deadline_after` and passed unchanged. No `Deadline` type, no setter on a
  socket, no global timer. A later end passed by a caller is that caller's explicit choice.
- `deadline_after` checks the bound before adding, so a duration whose end would not fit is `invalid`, never a trap
  and never a wrapped end. Zero and negative durations are `invalid`; there is no "no deadline" value.
- `remaining` clamps at zero and `is_expired` is `now() >= until`. Neither traps for any `Instant`, forged ones
  included, because the clock's reading is never negative and the subtraction happens only when the end is later.
- `connect_within` takes a `time.Duration`, the unit in the type, and keeps `invalid` for a budget of zero or less.
  Its documentation says that name resolution is not inside the budget.
- The doc example of `connect_within` is prose: a doc example imports only the documented module and cannot reach
  `std.time`. Its row files hold what the prose says.

## Forbidden

- Changing any existing function, row, struct layout or caller. `connect`, `set_deadline`, `Socket`, `Addr` and
  every row of `std.net` and `std.time` are as they were; `tests/net/connect_legacy_den_lobo.lu` replays the existing
  callers' shapes.
- Touching `std/x/tls`.
- Resolving any name or connecting off loopback in a row: every address is `net.loopback(p)`.

## Inputs, verified

- wolf-std trunk `d58f9e1`; wolf 0.2.41 (`0261597`) and lupin 0.1.63 (`5f1f1c9`), both from their published release
  archives with the published digests; `cargo xtask doctor` matches both pins.
- `net_connect_within` is in 0.2.41's prelude; lupin 0.1.63 answers `unsupported` for it ("`net_connect_within`
  does not resolve").
- The four signatures were first type-checked with stub bodies on 0.2.41 and 0.2.42, natively and on the checked
  machine, with no warnings.

## Prediction

The ten numbered claims and the plant's predicted red are in the prediction file. On macOS arm64 all ten held as
written. Claim 3: over 200 calls the end lay at most 0 ms past `before + within` on the checked machine and
natively, and 1 ms on lupin. The row asserts two exact predicates instead (`end - before >= within`,
`end - after <= within`), which need no tolerance. Claim 8: the held dial ended with `timeout` after 300 ms
natively and 301 ms on the checked machine, against a 300 ms budget, on its second attempt. The Linux leg of both is
in the full gate below.

## Evidence index

- Red first, at `a501dae` (rows committed, `std/` still equal to `d58f9e1`): the four new-behaviour rows fail by
  name, `fail(E0301)` on both compiler lanes (the functions do not exist) and `unsupported` at resolve on lupin. The
  legacy row passes on all three lanes before any change.
- Green at the head on macOS arm64: every row on every lane it is ledgered for, lupin's two `unsupported` cells
  naming their reason, plus `ledger-check`, `std-test --lint-conventions`, `fmt-lu` and `doctor`.
- The full gate, all fourteen `cargo xtask ci` steps, at the exact head on Linux x86-64, from the published release
  binaries; its record and every `END` line are in the pull request.
- The plant: one commit, one file, one hunk, off the line, on its own branch. It removes `deadline_after`'s bound
  check, so `millis(int_max)` traps on the addition. Red by name: `deadline-constructor-boundary`, on all three
  lanes, and nothing else.

| row | file | lupin | checked | native |
|---|---|---|---|---|
| deadline-constructor-boundary | `tests/time/deadline_constructor_boundary.lu` | run | run | run |
| deadline-clock-domain | `tests/time/deadline_clock_domain.lu` | run | run | run |
| connect-within-rows | `tests/net/connect_within_rows.lu` | unsupported (does not resolve) | run | run |
| connect-within-held | `tests/net/connect_within_held.lu` | unsupported (does not resolve) | run | run |
| connect-legacy-den-lobo | `tests/net/connect_legacy_den_lobo.lu` | run | run | run |

## Done-when

- The four functions are on trunk with their docs, the five rows ledgered as above, the CHANGELOG and README naming
  them.
- The full gate is green at the exact head on Linux x86-64, every `END` line parsed; the rows are green on macOS
  arm64; the plant is red by its one named row.
- wolf-std#161 is wholly resolved by `connect_within`.
- What is not claimed: a bound on name resolution (it needs a runtime resolver that does not exist yet), Windows
  qualification beyond what hosted CI runs, and any PAX result.

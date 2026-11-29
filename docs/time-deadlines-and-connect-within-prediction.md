# Prediction: deadline helpers in std.time and a bounded dial in std.net

Written before any change to `std/`, at trunk `d58f9e1` with wolf 0.2.41 and lupin 0.1.63.

## What changes

Four additive functions, the approved spellings:

```text
std.time:
pub fn deadline_after(within: Duration) -> Instant ! {invalid}
pub fn remaining(until: Instant) -> Duration
pub fn is_expired(until: Instant) -> bool

std.net (gains `use std.time`):
pub fn connect_within(addr: str, within: time.Duration) -> Socket ! {invalid, refused, timeout, io}
```

`connect_within` wraps `net_connect_within`, which wolf 0.2.41 already carries (`[os.net.connect.within]`), and
closes wolf-std#161. The three `std.time` functions read only `time_now_ms`. Nothing else in `std/` changes.

## Rows

| row | file | lanes |
|---|---|---|
| deadline-constructor-boundary | `tests/time/deadline_constructor_boundary.lu` | lupin, wolfc, native |
| deadline-clock-domain | `tests/time/deadline_clock_domain.lu` | lupin, wolfc, native |
| connect-within-rows | `tests/net/connect_within_rows.lu` | wolfc, native; lupin `unsupported` |
| connect-within-held | `tests/net/connect_within_held.lu` | wolfc, native; lupin `unsupported` |
| connect-legacy-den-lobo (std half) | `tests/net/connect_legacy_den_lobo.lu` | wolfc, native |

Each new row is committed failing by its own name before the function it tests.

## Numbered prediction

1. All four signatures type-check as written at wolf 0.2.41. A probe with stub bodies already compiled and ran on
   native and checked, so this is a confirmation, not a risk. Falsifier: any spelling change needed to compile.
2. `deadline_after` answers `invalid` for a zero or negative duration, and for a duration whose end would leave
   `int`, for example `time.millis(int_max)`, without trapping. Falsifier: a trap or a wrapped end.
3. A valid end lies on `now()`'s clock: `end - now()` read just before the call is at least `within` and at most
   `within + 5` ms. Falsifier: a smaller gap, or one more than 5 ms larger, on an idle host.
4. `remaining` is never negative and never traps. It answers zero for a past end, for an end equal to now, and for
   the most negative `int`. For an end at the largest `int` it answers `int_max - now` without overflow.
   Falsifier: a negative answer or a trap.
5. `is_expired(end)` is true from the moment `now() >= end`, so an end equal to now is expired. Falsifier: false
   at equality.
6. The two time rows run on all three lanes (lupin has served `time_now_ms` since 0.1.8).
7. `connect_within` answers a socket for a listening loopback port and `refused` for a closed one. It answers
   `invalid` for budgets of 0 and -5, before any dial. Falsifier: `io` for either refusal.
8. The held dial (backlog 1, nobody accepts) ends inside 3 s on every host. Linux and macOS end it with `timeout`
   at no less than the 300 ms budget; Windows refuses a dial past a full backlog. Falsifier: any dial outliving
   3 s.
9. lupin 0.1.63 reports both net rows `unsupported` because `net_connect_within` does not resolve there (already
   measured once with a bare call). Falsifier: lupin resolving it.
10. Every existing row stays as the ledger records it. The den and lobo shapes (`net.connect` then
    `net.set_deadline`, `net.close` on failure, `net.Socket { fd }` literals, and the read handlers over
    `{closed, timeout, io}`) compile and replay the same output before and after. Falsifier: any ledger cell or
    fixture output changing.

## Plant

One commit, one file, one hunk, off the line: `deadline_after` without its overflow guard, so a huge duration
traps on the addition instead of answering `invalid`. Predicted red: `deadline-constructor-boundary`, by name, on
all three lanes, and nothing else.

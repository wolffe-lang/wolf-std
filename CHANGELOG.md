# Changelog

## Unreleased

**`str.join` and `str.replacen` are linear.** #262. Both made a new string
for every part or match, copying everything built so far, so time and
memory grew with the square of the count: joining 3,000 short rows peaked
at hundreds of MiB, and 10,000 did not finish in 1 GiB. Each now sizes the
result, reserves once and copies each byte into place once. The answers
and signatures are unchanged.

**SHA-256 uses half the instructions or fewer.** `std.x.crypto.sha2`
keeps the SHA-256 chaining state and rolling 16-word schedule in native
`wrapping[u32]` scalars, hashes whole 64-byte blocks directly from caller
slices without copying or allocating per block, and renders hex digests
in one pass. SHA-256, and what is built on it, takes about half the
instructions or fewer on whole messages; no name or result changes.

**A forged file of -1 is `io` when a command starts, like any other.**
#250. `File { fd: -1 }` given to `set_fd`, `set_stdin`, `set_stdout` or
`set_stderr` closed the descriptor in the child, and given to
`start_foreground` as its terminal started the job without one. Each is
now `io` and starts nothing, as is every negative number. A program that
used such a file to close a descriptor calls `close_fd`, and one that
wants a job with no terminal calls `start_job`.

**A program can ask for the name of its machine.** #254.
`std.os.host_name()` answers the kernel's node name, on Linux, macOS and
PAX. It is read at every call, so a machine that was renamed answers its
new name; nothing is looked up, and a name that was never set is an empty
answer. `io`, `unsupported` (windows) and `utf8` (a name that is not text)
are the rows of the call it hands through. It needs `env`, like the rest
of `std.os`, so no importer's capabilities change.

**A program can change its root and its own priority.**
`std.process.chroot(path)` changes the root and leaves the working
directory where it is; call `env.set_cwd("/")` next.
`std.process.adjust_priority(delta)` adds to this process's nice value,
clamped to the host's range, and `std.env.priority()` reads it. The two
changes are in `std.process` because they need `exec`: in `std.env` they
would have made every package that imports it declare `exec`. No
importer's capabilities change, and a gate now builds a package that
declares `env` alone against `std.env`.

**A program can set another process's priority.**
`std.process.set_priority(pid, nice)` sets the nice value of the process
`pid` to `nice`, -20 to 19, never clamped and never relative. `invalid`,
`not_found` and `denied` keep a bad argument, a missing process and a
refused one apart. On linux the id names one thread; PAX stores the
value and does not schedule by it; windows answers `unsupported`.

The compiler and data pins move from wolf 0.2.45 to 0.2.48, and lupin
from 0.1.63 to 0.1.64. Programs that depend on this library meet what
those compiler releases changed: a literal that does not fit its type
(E0415) and a later argument that writes what an earlier one reads
(E1002) are now refused, and a close can answer `io` when the host
refuses it. No library source needed a change for them.

**A program can read what a signal does to it.** `std.signal.action(m)`
answers one meaning's action now and changes nothing: `ACTION_DEFAULT`
(0), `ACTION_IGNORED` (1) or `ACTION_HANDLED` (2), three new constants.
It takes any one meaning, `kill()`, `stop()` and the fault meanings
included, or a host number. macOS refuses the read for `kill()` and
`stop()` (`io`, 22 in `os_error()`); linux answers the default. windows
answers `unsupported`. It needs `env`, which `std.signal` already
reaches, so no importer's capabilities change.

**One directory entry at a time.** #187. `std.fs.open_dir_stream`,
`next_entry` and `close_dir_stream` use a fixed 4096-byte record buffer
and return raw byte names. The stream is not a snapshot. Existing
`entries`, `entries_at` and `Entry` are unchanged.

The compiler and data pins move from wolf 0.2.43 to 0.2.45. A literal
program path through a regular file now reports `io` (ENOTDIR, 20) on
the affected spawn paths rather than `not_found`. Bare-name search is
unchanged. The prelude gains twelve filesystem builtins plus `budget`
and `changed`; lupin stays at 0.1.63. No other new builtin is wrapped.

**P-256 verification shares point doublings.** #209. `verify` and
`verify_der` compute the two public point products together. The
branches depend on public data. Signing and key derivation still use
their fixed sequence of operations.

**Source change: `std.term.Mode` gains `raw_lf: bool`.** #165. A literal
must name this field. Add `raw_lf: false` to keep the old packed value.
If you are deriving a mode from an existing one, copy its `raw_lf`
instead. A true value preserves a terminal with `ONLCR` off, including
across `raw`, `raw_bytes`, `set_mode` and `restore_at_exit`. It is
independent of `raw_output`, which disables output processing altogether.
Update literals when adopting the compiler release that bundles this std.

**TLS clients can report the peer's handshake alert.** #206.
`complete_detailed` and `complete_alpn_detailed` preserve a peer's
alert description as `PeerAlert(n)`, except for `handshake_failure`
(40) and `no_application_protocol` (120), which have named rows.
`alert_name(70)` gives `protocol_version`. An alert before ServerHello
is not authenticated and does not justify a downgrade. Both calls close
the socket on refusal. The existing completion calls are unchanged.

**P-384 and RSA verification reserve their limb buffers before filling
them.** #188. The buffers stay in the caller's current region, under its
existing allocation limit. This reduces the cost of growing lists; it
does not reclaim allocations before that region ends. A loop that needs
a fixed memory ceiling still needs a bounded lifetime for its work.

**TLS clients can distinguish shutdown from truncation.** #133.
`client.read_detailed` reports `closed` only for authenticated
`close_notify`, `truncated` for a transport end without it and
`PeerAlert(description)` for another authenticated alert. Use
`client.alert_name` to name a description. The existing `client.read`
and `Client` literal are unchanged.

**The library's Ed25519 checks are strict.** #122. `cert.verify_signed_by`,
`client.verify_certificate_verify` and `jose.jws_verify_compact` call
`curve25519.verify_strict` where they called `verify`, so a public key
or commitment of small order is refused: `bad_signature` from the two
TLS checks, `false` from the JWS check. No signature or export changes,
and `verify` itself is unchanged.

- Honestly generated keys and signatures verify as before; the RFC 8032,
  RFC 8037 and certificate-chain rows pass unchanged.
- New rows `x/tls/cert/strict_small_order_row.lu`,
  `x/tls/client/strict_cv_small_order_row.lu` and
  `x/jose/jws_strict_small_order.lu` carry the identity key and signature
  that `verify` accepts over any message through each check's real input.
- A mixed-order key or commitment is still accepted (#123).

**Poly1305 reads each block in place.** `chacha20.poly1305` built a
17-element `List[int]` for every 16-byte block, 480 bytes of region per
16 bytes on the native tier: about 961 KiB to authenticate 32 KiB. A
caller that does each packet's work in a region of its own needed a
1 MiB region chunk per packet for it, and since wolf 0.2.42 that chunk
is mapped and unmapped every time (wolf-lang#1265). `absorb` now takes
the block's five limbs, read from the message at an offset (the final
partial block through its RFC 8439 2.5.1 padding, byte by byte), so a
call's region charge no longer depends on the message's length: native
288, checked 272, lupin 816 at any length.

- The tags are unchanged: every chacha20 row passes as before, the
  RFC 8439 A.3 reduction edge cases and partial-block vectors included.
- The new row `x/crypto/chacha20/poly1305_charge_flat.lu` holds the
  charge flat as a relation on all three lanes.
- The branch and index conditions depend on the length and the block
  offset only, as before. `seal` and `open` still copy the message for
  the MAC (`mac_data`) and build the cipher's output by `push`.

**Bounded resolution and absolute byte ends in std.net.** Part of #4.
At wolf 0.2.43, `resolve` and `resolve_until` return `List[str]` in host
resolver order. `connect_addrs_within` and `connect_addrs_until` dial
numeric addresses against one end across every attempt. `read_bytes_until`
and `write_bytes_until` use the earlier of an absolute end and the socket's
armed budget without changing it; a write end remains `timeout`.

- These are additive wrappers over the six released builtins. Existing
  calls and socket layouts stay unchanged. The earlier future-API
  promise of `List[Addr]` resolver elements is corrected to `List[str]`;
  `Addr` stays unchanged and a typed resolver awaits a separate review.
- No resolver TTL, cache, IDNA or pollable lookup is added. Tests resolve
  numeric literals only and dial loopback only. Lupin stays at 0.1.63;
  its new builtin cells are explicitly `unsupported`.
- Both binary and data pins move to wolf 0.2.43 (`4d7602bf`); the
  registry adds five anchors and removes none.


**Opt-in bounded certificate paths (`std.x.tls.cert`, wolf-std#176).**
`ValidationLimits`, `validation_limits_default` and
`validate_path_bounded` add separate peer/root occurrence, complete-byte,
active-peer-depth and global link-invocation budgets. Every call rejects
nonpositive fields with `invalid`; admission refusal or an actually
withheld eligible continuation returns `path_limit`, not an ordinary
certificate refusal. Reaching a cap without withholding work does not
invent truncation, and a fully validated path wins over earlier pruning.

Both lists finish framing/count admission before any body parsing.
Malformed peer bodies refuse; individually framed malformed roots are
skipped after consuming admission. Search remains supplied-order,
roots-first DFS, with complete-DER peer identity local to the active path.
RFC pathLen counts non-self-issued intermediates separately from resource
depth and excludes the target. Existing verification checks and exact-DER
Name comparison remain in force; identifiers do not replace signatures.

Existing `Cert`, `validate_path`, `validate_chain`, their refusal unions
and TLS client delegation are unchanged. No caller migrates implicitly.
The factory's 64 peers, 16 peer positions, 512 roots, 64 attempts and
1 MiB/2 MiB byte values remain provisional: freezing or releasing them
requires reviewed trust-bundle, boundary, timing and native peak evidence.
They are not a CPU deadline or a memory-ceiling guarantee.

**The wolf pin moves to 0.2.42; lupin stays 0.1.63.** No library
surface changes, and no ledger cell moves.

- The data pin moves v0.2.41 -> v0.2.42 (`02615972` -> `95e4053f`). The
  anchor registry gains one anchor, `os.hostname`, and loses none.
  lupin's conformance pin stays `5f1f1c94`.

**ALPN in the experimental TLS 1.3 client.** `begin_alpn` offers ordered
opaque byte names and `complete_alpn` returns the authenticated selection
beside the existing connection type. `alpn_of` is the pure response parser.
Malformed responses, unoffered selections and peer alert 120 refuse by
name. Empty offers retain the legacy ClientHello bytes; existing client
calls and public connection layouts are unchanged. Offers must fit the
existing 16 KiB single-record ClientHello profile. No production server
surface or HTTP/2 engine is added.

**An operation's end in `std.time`, and a dial with a budget in `std.net`
(wolf-std#161), at wolf 0.2.41 / lupin 0.1.63.** Additive only: no
existing signature, row or layout changes.

- `time.deadline_after(within) -> Instant ! {invalid}` is the monotonic
  instant `within` from now. A zero or negative duration is `invalid`,
  and so is one whose end would not fit in an `int`: the bound is
  checked before the addition, so the call never traps.
- `time.remaining(until) -> Duration` is what is left, clamped at zero;
  `time.is_expired(until) -> bool` is `now() >= until`. Neither traps,
  for any `Instant`.
- A caller computes one end and passes the same value through every step
  of an operation; nothing renews it, and nothing outside the calls that
  take it is interrupted by it.
- `net.connect_within(addr, within) -> Socket ! {invalid, refused,
  timeout, io}` is `connect` with one budget over every address the host
  gives for `addr`. Name resolution happens before the budget starts and
  is not bounded by it. `std.net` now imports `std.time`.
- The reference interpreter does not resolve `net_connect_within`, so
  the two dial rows are `unsupported` there. New rows:
  `tests/time/deadline_constructor_boundary.lu`,
  `tests/time/deadline_clock_domain.lu`, `tests/net/connect_within_rows.lu`,
  `tests/net/connect_within_held.lu`, and
  `tests/net/connect_legacy_den_lobo.lu`, which replays the existing
  callers' `std.net` shapes.

**The pins move to wolf 0.2.41 and lupin 0.1.63.** No library surface
changes.

- The checked machine runs three rows it declined at 0.2.40:
  `json/pretty_and_escape`, because a `match` reads a place scrutinee
  instead of moving it (wolf-lang#882), and `list/sorted_tier` and
  `x/list_eq/dedup_and_affixes`, because a type parameter binds through
  `List[T]` (wolf-lang#402). `json/number_posture_and_depth` and
  `json/parse_misses` still stop at the checked machine's call-depth
  budget.
- The data pin moves v0.2.40 -> v0.2.41 (`b333b9da` -> `02615972`). The
  anchor registry gains six anchors and loses none. lupin's conformance
  pin stays `5f1f1c94`.

**Held directories in `std.fs` (wolf-std#141), at wolf 0.2.40 / lupin
0.1.62.** A program can now hold a directory open and work on the names
inside it, whatever the directory's path has become.

- `fs.DIRECTORY` is open-mode bit 32. `fs.open_dir(path) -> File ! {not_found,
  denied, invalid, io}` opens a directory, refusing anything else and a
  final symbolic link. A linked directory (macOS's `/tmp`) is opened by
  resolving its path first: `fs.open_dir(fs.realpath(path)?)`.
- Calls relative to a held directory: `open_dir_at`, `open_at`,
  `stat_at`, `lstat_at`, `remove_at`, `remove_dir_at`, `create_dir_at`,
  `symlink_at`, `link_at` (a final link is linked itself),
  `link_followed_at` (a final link is followed) and `entries_at`. The
  held directory is an ordinary `fs.File`, passed by read, so one handle
  may be both sides of a `link_at`; `entries_at` takes it `mut`.
- A walk that goes down only by `open_dir_at` is not carried out of its
  tree by a directory swapped for a link: `tests/fs/at_escape_rows.lu`.
- `fs.open_mode`'s doc names bit 32; its signature and rows are unchanged.
- Windows answers `unsupported` to the held-directory calls and refuses
  bit 32 as `invalid`. The reference interpreter serves bit 32, checks
  each call's shape and then refuses the call by name.
- New rows: `tests/fs/open_dir_rows.lu`, `at_shape_rows.lu`,
  `at_walk_rows.lu`, `at_make_rows.lu`, `at_escape_rows.lu`, and a
  comptime refusal for each of the nine builtins.

**The record of a file system in `std.fs` (wolf-std#141), at wolf 0.2.40
/ lupin 0.1.62.**

- `fs.statfs(path) -> FileSystem ! {not_found, denied, io}` answers the
  record of the file system that holds `path`: block and fragment sizes,
  blocks, free and available, files and free files, the longest name,
  the read-only and set-id flags, the type number and the identity.
  `available * fragment_size` is the room an unprivileged writer has.
- `fs.FileSystem` names the twelve words; its `have` word says which ones
  the host answered, and `fs.has_answer(v, word)` reads it. Windows
  answers the space words only, in bytes.
- **Build a `FileSystem` with `fs.file_system(words)`, not with a struct
  literal.** If a later wolf answers another word, the struct gains a
  field and a literal stops compiling; `file_system` keeps compiling.
- The reference interpreter answers a missing path's `not_found` and
  refuses a record by name (it has no `statfs`). New rows:
  `tests/fs/statfs_rows.lu`, `tests/fs/statfs_missing_row.lu`,
  `tests/fs/file_system_pure.lu` and a comptime refusal.

**Two handle calls in `std.fs` (wolf-std#141), at wolf 0.2.40 / lupin
0.1.62.** Both builtins shipped in earlier wolf releases and had no
`std.fs` function.

- `fs.copy_chunk(mut src, mut dst, max) -> int ! {eof, io}` makes one
  copy the host performs, at most `max` bytes from `src`'s position to
  `dst`'s, both advancing, and answers how many bytes moved. A program
  loops until `eof`: how many bytes one call moves is the host's choice.
- `fs.set_file_mode(mut f, mode) -> () ! {denied, invalid, io,
  unsupported}` sets the permission bits of the file a handle holds,
  whatever its name is by now (`fchmod`). Windows answers `unsupported`.
- Both run on all three lanes, the reference interpreter included. New
  rows: `tests/fs/copy_chunk_rows.lu`, `tests/fs/set_file_mode_rows.lu`,
  and a comptime refusal for each builtin.

**No division on secrets (#159, wolf-std#151).** The crypto modules and
Bech32 compute the same answers without dividing, so neither build tier
puts a hardware divide on a key.

- `std.x.crypto.curve25519` reads each scalar bit with a shift instead of
  `kb / pow2(t % 8) % 2`, which the x86-64 release tier compiled to a
  `div` of the secret scalar byte on every ladder step. Field carries,
  freezing, byte encoding, the clamp and signing's scalar reduction are
  shifts and masks; `floordiv` and `pow2` are gone.
- `std.x.crypto.chacha20`'s Poly1305 carries, clamp and tag words, and
  `std.x.crypto.sha2`'s HKDF counter and hex nibbles, are shifts and masks.
- `std.bech32` reads its alphabet in a constant 32-step pass instead of
  returning at the match, folds case and the checksum generator without
  branches, regroups bits by shifts, and refuses an invalid character
  only after reading the whole string. Encoding picks each character the
  same way instead of indexing the alphabet. One decoder and one encoder
  serve every caller; answers are unchanged, and a new row pins every
  character, position and byte width.
- `cargo xtask codegen`, a new gate step (and a step of `ci` and the
  workflow's `gates` job): it builds the four modules' default and
  release objects on the host target, fails by function and offset on any
  integer division instruction, and runs their published-vector rows in
  the release tier. Windows hosts skip it loudly. It is an
  instruction-level gate, not a timing measurement.
- `docs/dw03-std-for-age.txt`'s "no IDIV in the release counterparts" is
  corrected in place.

**The runtime-backed wait (#150), at wolf 0.2.40 / lupin 0.1.62.**
The pins now carry the runtime calls that complete the one-wait surface.

- `std.poll` lazily owns a readiness set, one wait for files, sockets and
  meanings together, real `HANGUP`/`ERROR` facts, no sweep of narrow waits.
  At most 256 entries per waiter; the 257th registration is `io` without
  changing it. `modify` and `remove` keep their existing error rows.
- `net.write_some` makes one non-parking send and counts the bytes taken,
  or answers `busy`; `unix.peer_credentials` reports a connected Unix
  peer's pid and effective user/group ids. macOS reports pid -1 after
  peer close. The Windows narrow socket-read fallback is retained.
- The pty-child row and start_session docs distinguish the spawn's
  pre-exec state from a shell taking the mapped slave afterwards; both
  normal EOF and a controlling shell's SIGHUP are checked (#147).
- The prediction, red-first evidence and host-dependent gates are in
  `docs/sc83-poll-on-the-one-wait.txt`.

**One wait (#146), at wolf 0.2.39: `std.poll`.** A server that owns pty masters, pipes, a
listener and its clients, a timer and signals waits in one place and
learns of every ready handle, so no busy handle starves the rest.

- `std.poll` is new: `Waiter`, an owned set of entries; `open()`,
  `add_file(w, f, interest)`, `add_socket(w, s, interest)` and
  `add_listener(w, l)`, each answering the entry's key; `modify`,
  `remove`, `len` and `close`; and `wait(w, meanings, deadline_ms)`,
  which answers every ready entry with its facts (`READ`, `WRITE`) and
  the meaning it took. `HANGUP` and `ERROR` are declared and not yet set.
- At wolf 0.2.39 a waiter holds files (with a set of meanings) or
  sockets (read interest, no meanings). Files and sockets together,
  sockets with meanings or `WRITE`, and files with no meanings answer
  `unsupported` on every host, held by rows. The runtime calls that would
  serve them, a socket write that says what it took, and a Unix peer's
  credentials are stated in `docs/sc82-one-wait.md`; `std.net` and
  `std.net.unix` carry the last two as contracts.
- `fs.write_some` gains the partial-write loop as a runnable example;
  `signal.wait_fds` and `net.wait` are unchanged and documented as the
  narrow forms.

**Sessions and pseudo-terminals (#143), at wolf 0.2.39 and lupin 0.1.61.**
An ssh server can run each remote command in a session of its own and
answer a terminal request by running a login shell on a pty.

- `std.process` gains `start_session(c, defaults)`, a child that leads a
  new session with no controlling terminal; `lead_session()`, this
  process into a session of its own (`denied` for a group leader), the
  step a server takes in a fork's child before its exec; and
  `own_session()`, this process's session id.
- `std.term` gains `Pty { master, slave }` and `open_pty()`;
  `pty_name(master)`, the slave's name; `set_size(tty, size, xpixels,
  ypixels)`, all four of a window's fields, the pixels included;
  `attr(tty, op)` and `set_attr(tty, op, value)`, one setting by its RFC
  4254 opcode; and `open_controlling(name)`, which opens a terminal as
  this process's controlling terminal and says so, or answers `io` and
  holds nothing. `Pty`'s doc gives the order a server follows.
- Windows answers `unsupported` for every new call. lupin 0.1.61 answers
  the rows decided before a session or a terminal and refuses the rest
  by name.
- The pins move to wolf 0.2.39 and lupin 0.1.61. The lupin cells lupin
  0.1.59 to 0.1.61 advanced now run, and `std.os`'s `name` and `arch`
  examples run on lupin.

**The password hash (#138): scrypt, in crypt's `$7$` form.** PAX's
`passwd`, `login`, `su` and `sudo` get a memory-hard hash whose shadow(5)
lines Ubuntu's crypt also reads.

- `std.x.crypto.scrypt` is new: scrypt (RFC 7914) and PBKDF2-HMAC-SHA-256
  (RFC 8018 §5.2): `salsa20_8`, `blockmix`, `romix`, `pbkdf2_hmac_sha256`,
  `scrypt(password, salt, n_log2, r, p, dk_len, cap)` and
  `memory(n_log2, r, p, dk_len)`, the peak octets `scrypt` checks against
  the caller's cap before it allocates. Refused by name: `bad_n`,
  `bad_rp`, `over_cap`, `bad_dk_len`, and PBKDF2's `bad_count`. Every
  vector RFC 7914 prints passes; the two N = 2^20 ones run in the local
  record only. ROMix is not constant-time, by scrypt's design (the
  module header says what is and is not).
- `std.x.crypto.passwd` is new: the crypt(5) `$7$` string. `hash` gives
  the exact string Ubuntu 24.04's crypt gives for the same password,
  salt and cost; `verify` checks a stored string and compares the key in
  constant time; `gen_salt` encodes octets the caller drew from the OS
  random source; `parse` and `encode` are the string's two directions.
  Another crypt method is `unsupported`, and an empty, locked or
  malformed field is refused by name. A password with a zero octet hashes
  every octet here, where crypt(3) stops at it.

**The public-PKI TLS client (#132, wolf-std#101).** `std.x.tls.client`
completes a TLS 1.3 handshake with servers whose certificates are RSA,
RSA-PSS or ECDSA P-384, and with github.com:443 given a distribution's
root bundle as DER.

- `std.x.crypto.rsa` is new: RSASSA-PKCS1-v1_5 and RSASSA-PSS
  verification (RFC 8017) over SHA-256, SHA-384 and SHA-512. Verify only.
  `public_key` and `parse_public_key` refuse by name a modulus under 2048
  bits (`small_modulus`) or over 4096 (`large_modulus`), an even one
  (`bad_modulus`), an exponent that is even, below 3, at least n or at
  least 2^256 (`bad_exponent`), and non-strict DER (`der`). PKCS#1 v1.5
  verification encodes and compares, so a DigestInfo without its NULL
  parameters is rejected.
- `std.x.crypto.p384` is new: ECDSA P-384 verification (FIPS 186-5, SEC 1,
  SP 800-186): `verify`, `verify_der`, and `verify_digest_der` for a
  digest of any length.
- `std.x.tls.cert`: `validate_path(chain, hostname, roots, now)` builds a
  path from the leaf to a caller-supplied root set (concatenated DER),
  depth-first with backtracking. Certificate signatures verify under
  Ed25519, ECDSA P-256 (SHA-256) and P-384 (SHA-256/384/512), RSA PKCS#1
  v1.5 and RSASSA-PSS. The leaf's keyUsage must allow digitalSignature and
  its extendedKeyUsage serverAuth; an issuer's extendedKeyUsage must allow
  serverAuth. SAN matching follows RFC 9525: `san_matches` accepts a
  wildcard only as the whole left-most label. `host_matches` is unchanged.
  `validate_chain` is now `validate_path` with one anchor.
- New refusals, each by name: `weak_key` (an RSA key under 2048 bits or
  with a bad exponent, anywhere in the path), `bad_usage` (keyUsage or
  extendedKeyUsage), `name_constraints` (nameConstraints are refused, not
  evaluated). SHA-1, P-521, Ed448, a P-256 key under SHA-384 or SHA-512,
  RSASSA-PSS keys and RSA moduli over 4096 bits stay `unsupported_alg`.
  **Breaking for exhaustive matches:** `validate_chain`, `validate_path`,
  `verify_signed_by`, `client.complete` and
  `client.verify_certificate_verify` carry the new rows; `client.named`
  and `client.row_name` name them. The `Cert` struct gains `sig_params`,
  `spki_curve`, `has_eku`, `eku` and `has_name_constraints`.
- `std.x.tls.client` offers and verifies six signature schemes:
  `ed25519`, `ecdsa_secp256r1_sha256`, `ecdsa_secp384r1_sha384` and
  `rsa_pss_rsae_sha256/384/512` (`signature_schemes`). A weak RSA leaf key
  is `weak_key`.
- Vectors: every case of 17 Wycheproof RSA files (3395) and 4 P-384 files
  (1798), each decided again by an independent Python checker written
  from the specifications; a test PKI built and verified by an OpenSSL
  binary (`vendor/vectors/pki/sc79`). Interop rows against an OpenSSL peer
  for every key type and against github.com live in
  `docs/sc79-witness/interop/`. The test count is 624.

`std.map.get` reads through the language's index `m[k]`, as `has`
already does, and copies only the selected value (wolf-std#109). Missing
keys still raise `none`; the public signature and `cmp.Eq` bound are
unchanged. It now returns an independent value on every machine: on the
compiler tiers a List-valued result used to alias the stored value,
contrary to the memory model; lupin already copied it. Mutating the
returned List no longer changes the map's stored List. `get_or` and
`tally` inherit the lookup without changing their bodies. Lookup no
longer materializes a `pairs()` list or compares every entry through
trait dispatch; its algorithm is the runtime's, so a hashed runtime
benefits it directly. Eight regression files bring the test count to 577.
The full 10k program stays mandatory on checked and native; lupin runs a
1k companion and records 10k as slow at its 60-second ceiling. Its old-walk
char comparison is explicitly unsupported, with the exact refusal gated.

## 2026-11-03 — a strict Ed25519 verify (#121)

`std.x.crypto.curve25519.verify_strict(pubkey, message, sig)` is new
(wolf-std#120). It checks everything `verify` checks and also answers false
when the public key A or the commitment R has small order, meaning [8]P is
the identity. RFC 8032 accepts those points, and `verify` still does: with A
= the encoded identity and R || S = that identity then 32 zero bytes, it
answers true for every message. `verify`'s body is byte-for-byte unchanged;
its doc comment now names the difference. No caller moved. An independent
Python generator, written from the curve equation, derives the eight
small-order points and their six non-canonical encodings and emits eight
new test files, which bring the count to 569. No Wycheproof ed25519 verdict
changes. On linux x86-64 native the strict check costs about 1% of a
verify. A mixed-order point is not refused; a prototype [L]A check is
measured at about +41%, and left as a named follow-on.

## 2026-11-03 — bounded incremental SHA-2 (#115)

SHA-256 and SHA-512 keep their message schedules in the state and reset
their block buffers in place. Incremental hashing now holds constant
working storage instead of allocating into the caller's region per block.
Public functions, digests, constant-time indexing and toolchain pins are
unchanged; SHA-384 and the HMAC/HKDF callers share the fix. Two region-cap
regressions bring the test count to 561. Linux native and release witnesses
verify digests through 1 GiB under a hard 2 GiB process cap.

## 2026-10-31 — std at wolf 0.2.36 / lupin 0.1.58: the builder over bytes, the invocation name (#110)

**The pins.** wolf 0.2.35 -> **0.2.36** (`v0.2.36`, tag object `86d61559`
at `5adf3d91`, release 427033151; linux x86-64 `d383c74c…`, binary
`f7b73fba…`) and lupin 0.1.56 -> **0.1.58** (`v0.1.58` at `6240efe5`;
linux x86-64 `34f52792…`, binary `47c646a6…`; 0.1.57 skipped for its
SIGPIPE defect), both from the release archives by digest, the API read
twice and set-equal to homebrew-wolf#47's table, the downloads hashed twice. lupin's
conformance pin moves `294d626` -> `a5378e3f` for the first time since
#55. The data pin moves v0.2.35 -> v0.2.36 (`cf0c13d3` -> `5adf3d91`,
693 -> 706 anchors, 13 added, none removed; `spec/05-conformance.md`
moves with it: the trap set gains `argument-utf8`, and
`[exec.checked.argv]` arrives). 0.2.36's archive bundles this
repository at `78b9d3cb` (#96).

**The builder (wolf-std#108).** `std.strbuf` holds its
contents' UTF-8 bytes in a growable `List[byte]` instead of a `str`
rebuilt by `+=`. `push_str` pushes its argument's bytes through the
`bytes()` view, `push` a scalar's by its width rule, `to_str` validates
and copies once, and `insert`, `remove` and `truncate` check their
offsets with the language's checked slice, so their `bounds` traps are
the ones they always were. Every signature is unchanged. Measured with
#108's own witness (64-byte lines, wolf 0.2.36): at trunk, on linux x86-64
in a 12 GiB container, 1 MiB took 3.8 s at 8.2 GB resident and 2, 4, 6,
8 and 64 MiB were killed at the cap within 7 s, on the debug and release
tiers alike; after, 64 MiB takes 0.22 s (debug) and 0.15 s (release) at
258 MiB there, and 0.08 s / 0.05 s on macOS arm64, beside the issue's
`List[byte]` control at 0.18 s and 194 MiB. Inside a 64 MiB region cap
trunk's builder trapped `alloc-contract` on every machine before 8 MiB.
API-CONVENTIONS §8 gains the builder amendment.

**The invocation name (wolf-std#98).** `env.arg0() -> str`
(argv[0] as invoked) and `env.args_bytes() -> List[List[byte]]` (every
argument as bytes, the name first), over wolf-lang#904's `env_arg0` and
`env_args_bytes` (`[os.env.argv]`). `args`, `arg` and `arg0` document the
`argument-utf8` text trap. Witnessed by hand on the native, release and
checked machines (`conform-run --checked --argv-hex`), and refused by
name on lupin 0.1.58 (wolf-interp#295; wolf-interp#312 mirrors it unreleased).

**Rows.** 4 new (`strbuf/build_bounded`, red at trunk on every machine
and the plant's red row; `env/arg0_rows`; `env/comptime_refuses_arg0`
and `comptime_refuses_args_bytes`, the comptime sandbox's E0701 at the two builtins).
559 tests and 554 doc examples, from 555 and 552. The pins move two
lupin cells to `run`, each in its own commit: `fs/read_into_rows`
(0.1.57 resolves `List.reset`, wolf-interp#289) and
`time/local_format_rows` (0.1.57 resolves a declared return mark before
a same-named module function, #90's `format` collision). The bound row
is `slow` on lupin (its `mut` writeback copies the list every call) and
`unsupported` on the checked machine (its budgets); `env/arg0_rows` is
`unsupported` on lupin.

**For the next release.** wolf 0.2.37's `STD-PIN` is this branch's merge
sha. When lupin mirrors wolf-lang#904 (0.1.59), `env/arg0_rows` goes red on lupin
and flips deliberately.

## 2026-10-23 — std at wolf 0.2.35 / lupin 0.1.56: the thirteen calls, the thirteen cells, in-place helpers (#96)

**The pins.** wolf 0.2.34 -> **0.2.35** (`v0.2.35` at `cf0c13d3`,
release 421613621; linux x86-64 `4cc4045b…`, binary `def1d450…`) and
lupin 0.1.55 -> **0.1.56** (`v0.1.56` at `28547b4`, release 421458363;
linux x86-64 `ad703550…`, binary `991d54cf…`), both from the release
archives by digest, the API read twice and the downloads hashed twice;
lupin's conformance pin stays `294d626`. The data pin moves v0.2.34 ->
v0.2.35 (`9da7bdcf` -> `cf0c13d3`, 672 -> 693 anchors, 21 added, none
removed; `spec/05-conformance.md` moves with it: the trap set gains
`stack-overflow`). 0.2.35's archive bundles this repository at
`2386522e` (#90).

**The thirteen cells** homebrew-wolf#46 measured at the release candidate, re-measured
at the published pair (trunk's tree, only the pins moved: exactly these
thirteen and nothing else) and flipped in three commits: the nine
`json/*.lu` rows run natively (wolf-lang#870's spilled union); `fs/sync_rows`,
`term/restore_rows` and `time/monotonic_ns` run on lupin (its 0.2.34
mirror); `term/mode_bits_set` is `unsupported` on lupin, which now
refuses `os_term_set_mode` by name. `std.json`'s header no longer says
the wolfc lane is dark for it (#93).

**The wrappers** (wolf-std#87, #88; every one delegates to one builtin;
the spellings beyond the issues are rulings asked, each built as
recommended):

- `process.core_limit() -> CoreLimit ! {unsupported}` (`CoreLimit {
  soft, hard }`, -1 unlimited), `process.set_core_limit(soft, hard) ->
  () ! {denied, invalid, unsupported}`, `process.core_off() -> () !
  {unsupported}` (wolf-lang#847, `[os.proc.core]`).
- `fs.adopt(fd) -> File ! {invalid, io, unsupported}` (`[os.proc.adopt]`).
- `os.name() -> str`, `os.arch() -> str` (`[os.uname]`).
- `fs.access(path, mode)`, `fs.fstat_record(mut f) -> Info ! {io}`
  (the path record's twenty words, typed), `fs.lock(mut f,
  kind)` / `fs.unlock(mut f)` with `fs.LOCK_SHARED` and
  `fs.LOCK_EXCLUSIVE`, `fs.mkfifo(path, perm)`, `fs.set_nonblock(mut f,
  on)`, `fs.write_some(mut f, b) -> int ! {busy, invalid, io}` (wolf-lang#848).
- `fs.open_mode(path, mode)` with `fs.NOFOLLOW` (open-mode bit
  16, and the moded open std did not have; modes 3 and 5 reachable from
  std for the first time), and `signal.WAIT_WRITE` (bit 62 of a
  `wait_fds` element). These are std's first `pub const` items.
- `signal.host(n)` keeps its released total signature; the
  C library's numbers it can name are refused `invalid`, by name, by
  `ignore_one`, `reset_one` and `process.exit_signal` from 0.2.35, and
  the docs say so.

**In place (#92).** `std.list`'s `set`, `insert`, `remove`,
`swap_remove`, `swap`, `clear`, `truncate`, `reverse`, `fill`, `pop`
and `sort_by` change the caller's list in place (an index store of a
`copy`, the builtin `pop` and `clear`) instead of rebuilding a fresh
list and assigning it back. Signatures unchanged. A call keeps nothing
(a region's ledger flat over 200 turns on every machine, the rebuilding
shape's grown), and the `mut` parameter is ambient-clean
(`[mem.region.outer-write]`), so the calls run inside a caller's
`region` block on a list declared outside it, which was E1010. `push`
and `extend` are unchanged. std adds no `list.reserve`/`list.reset`:
the language's methods are the spellings.

**A read into a caller's buffer (#94).** `fs.read_into(mut f, mut buf,
max) -> int ! {eof, io}`: `buf`'s contents become the bytes read, its
storage kept; the builtin's chunk lives in a region the call opens, so
a loop of reads keeps nothing per call (measured: 1,500 one-byte reads,
the live total flat). No new builtin was needed for that; a true
zero-allocation read would be one (listed, not filed).

**Rows.** 28 new (`process/core_limit_rows`, `core_off_end`,
`fs/adopt_rows`, `adopt_inherited`, `os/host_rows`,
`signal/reserved_rows`, `wait_write_rows`, `fs/access_rows`,
`nofollow_rows`, `lock_rows`, `fstat_record_rows`, `mkfifo_rows`,
`nonblock_rows`, `read_into_rows`, `list/in_place_rows`,
`in_place_allocates_nothing`, and twelve `comptime_refuses_*`; not
`fs_write_some`'s, whose `List` the comptime engine cannot build).
552 tests and 552 doc examples (1,656 lane runs: 1,654 `exit(0)`, the
two `std.os` mirror lags), from 524 and 533. lupin 0.1.56 resolves none of the thirteen names
(wolf-interp#277, #278) nor `List.reset` (#289): those rows are
`unsupported` there, `fs/nofollow_rows` `divergent(stdout)` (bit 16
answered `invalid`), and `std.os`'s two examples mirror-lagged.

**Windows' lupin column.** Where lupin 0.1.56 answers a windows row
before any refusal — `os_fork`'s, `os_signal_wait_fds`' and every
`[os.term]` call's `unsupported`, a host number past its windows shape,
no symbolic link — seven rows run on lupin there (`process/fork_rows`,
`signal/wait_fds_rows`, `term/mode_bits_set`, `fs/realpath_rows`, and the
new `signal/reserved_rows`, `fs/nofollow_rows` and
`signal/wait_write_rows`), beside the two fork-probed new rows:
`lupin-windows` cells, six read from wolf-interp v0.1.56's source and
the seventh measured, all held by CI's windows rig (run 39977416300).

**One cell for the runners.** `x/crypto/sha2/cavp_sha384_long.lu` is
`slow` on lupin off windows: its 50M-step refusal ran 55–56.5 s
on CI's ubuntu runners at lupin 0.1.55 and 59.8–60 s at 0.1.56, past the
60 s ceiling twice; windows' 180 s ceiling still observes it
(`lupin-windows = "unsupported"`). Re-measure at the next lupin pin.

**For the next release.** wolf 0.2.36's `STD-PIN` is this branch's
merge sha. std adds no prelude name. When lupin mirrors 0.2.35 (wolf-interp#296 and wolf-interp#303,
and wolf-interp#277, #278), the lupin cells above and the two
`LUPIN_MIRROR_LAG` entries go red and flip deliberately.

## 2026-10-22 — local civil time and C-locale strftime (#90)

`std.time` adds `Local { year, month, day, hour, minute, second, nanos,
offset_s, is_dst, abbrev }`, `local`, `local_in`, `offset_at`, the pure
explicit-offset inverse `to_unix`, and pure `format`. The reader uses
host TZif v1/v2/v3 files (`TZDIR`, `TZ`, `/etc/localtime`) and explicit
POSIX TZ rules; complete bare rules do not depend on readable zone files
or the host filename grammar. Malformed bare names are refused before
file lookup using a portable zone-name alphabet; colon/absolute paths
remain host file operations, including Windows drive-absolute paths.
It does not bundle tzdata or a libc binding. Missing or
malformed explicit zones answer `zone`, host access failures `io`;
`local` defaults an unresolvable setting to UTC. Files charge Fs/Env,
not Clock. The inverse keeps a fold's supplied offset and does not
normalize a fabricated gap. Nanos are retained as data, zero on a
seconds lookup, ignored by the seconds inverse and formatter.

The format subset includes all conversions in the #90 contract, GNU
padding flags and widths (bounded at 4096), and C-locale `%c/%x/%X`.
Unknown/incomplete conversions answer `format`. Thirteen new test rows
hold five real TZif fixtures (9461 bytes), DST gaps/folds, Lord Howe's
half-hour DST, pre-1901/2038/future edges, POSIX rule variants, malformed
input, pure contract traps and the Fs comptime refusal. Lupin 0.1.55
runs the normal cases; its format-mark/function-name collision leaves
`local_format_rows` unsupported, and it still refuses comptime.

`cargo xtask time-oracle` compares 10,000 cells with BSD/GNU date; the
macOS leg runs in tier full. Historical fixture checks do not copy
Darwin strftime's wrong historical `%z` answers. No pin moves. At the
0.2.35 std pin, aspen and boreutils' `date`/`ls` can adopt the new
surface; #85's collation half remains open. See `docs/sc70-local-time.md`
for the prediction, exact surface, evidence and requested rulings.

## 2026-10-21 — std at wolf 0.2.34: the fork, the editor's calls, the exclusive create, Mode's bits 5–7 (wolf-std#76's prose) (#86)

**The pin.** wolf 0.2.33 -> **0.2.34** (`v0.2.34` at `9da7bdcf`,
release 419552903; linux x86-64 `88a9dd3d…`, binary `2bfaf7b8…`), from
the release archives by digest; lupin stays **0.1.55**, wolf 0.2.34's
pairing, which resolves none of 0.2.34's seven new names
(wolf-interp#268, #269). The data pin moves v0.2.33 -> v0.2.34
(`85dab5d7` -> `9da7bdcf`, 664 -> 672 anchors: `os.clock.ns`,
`os.editor.calls.note`, `os.fs.realpath`, `os.fs.sync`, `os.proc.fork`,
`os.proc.fork.note`, `os.signal.wait.fds`, `os.term.restore`; none
removed). 0.2.34's archive bundles this repository at `e036bec`.
Trunk's 497 tests and 519 doc examples are green at the bare pin.

**The wrappers** (each spelling a ruling owed, implemented as
recommended in its own commit; every one delegates to one builtin):

- `process.fork() -> Fork ! {busy, io, unsupported}`, `Fork { pid,
  child }` and `process.is_child(f)` (wolf-lang#803): the
  parent's `pid` and a `Child` every table call serves, the child's
  `pid` 0. `busy` while any task is live; `unsupported` as a row on the
  checked machine and on windows.
- `term.Mode` gains `raw_cr`, `raw_output`, `strip8` (bits 5–7, whose 0
  is the usual setting); `pack` and `unpack` carry them,
  so a mode read and set back is exact again on a terminal set
  otherwise (0.2.34 writes the usual setting for a mode without them).
  `raw` keeps the three as found, so it sets what it set before;
  `term.raw_bytes(m)` sets `raw_cr` and `raw_output` and clears
  `strip8`, C yew's raw mode. **A `term.Mode { … }` literal now names
  ten fields** (#66's precedent): yew's `rawios` and wolf-book's chapter 34
  listing name seven and need the three.
- `term.restore_at_exit(tty, m, bytes)` (wolf-lang#804): the
  runtime restores the mode and writes the bytes on every exit it owns.
- `signal.wait_fds(files, set, deadline_ms) -> Wake ! {invalid, io,
  unsupported}`, `Wake { meaning, ready }` .
- `fs.sync(mut f)`, `fs.sync_dir(path)` (windows `unsupported`),
  `fs.realpath(path)`; the exclusive create `fs.create_new(path)` and
  `fs.create_new_with_mode(path, mode)` over open mode 4 (
  no `fs_create_new` in the toolchain). `sync`'s doc spells the atomic
  save.
- `time.monotonic_ns()` over `os_clock_ns`, the module header's reviewed
  contract landed verbatim (the 0.2.34 CHANGELOG calls it `now_ns`).

**Rows.** 14 new: `process/fork_rows`, `term/restore_rows`,
`term/mode_bits`, `term/mode_bits_set` (lupin `divergent(stdout)`: its
shape still refuses bits 5–7, wolf-interp#268), `signal/wait_fds_rows`,
`fs/sync_rows`, `fs/realpath_rows`, `fs/create_new_rows` (three lanes),
`time/monotonic_ns`, and five `comptime_refuses_*` (`os_fork`,
`fs_sync`, `fs_sync_dir`, `fs_realpath`, `os_clock_ns`; the two
builtins that take a `List` are unreachable at comptime). `term/rows`'
literals name the three new fields. 511 tests, 528 doc examples (was
497 and 519).

**wolf-std#76's prose.** `text`'s, `ignore_one`'s, `reset_one`'s,
`exit_signal`'s, `wait_status_core`'s and `poll_core`'s docs and the
#78 rows' and `text_zero`'s headers say what lupin 0.1.55 answers,
measured; musl's words for signal 0 stay unmeasured (no release archive
targets musl).

**For the next release.** wolf 0.2.35's `STD-PIN` is this branch's
merge sha. The prelude delta is none (std adds no prelude name); 0.2.34's
"Not wrapped yet" line retires for that std. When lupin mirrors the seven
(wolf-interp#276), the lupin cells of the six rows that name them, and
`term/mode_bits_set`'s `divergent(stdout)`, go red and flip deliberately.

## 2026-10-20 — std at lupin 0.1.55 (wolf-std#80, with #76) (#83)

**The pin.** lupin 0.1.54 -> **0.1.55** (`v0.1.55` at wolf-interp
`e642f26`, release 418932753; linux x86-64 `1152abc0…`, binary
`ad52ee96…`), from the release archives by digest; its conformance pin
stays `294d626d`. wolf stays **0.2.33** (`85dab5d7`). Nothing under
`std/` changes: r39 ships this tree as wolf 0.2.34's `STD-PIN`.

**What 0.1.55 moves here, as #78 wrote down.** wolf-interp#264's lupin resolves
wolf 0.2.33's five calls, answers their shape rows and windows'
`unsupported`, then refuses a well-formed call by name, and lets
`text(0)` pass its shape before refusing it by name. So, on the lupin
lane: `signal/one_rows.lu` and `process/poll_core_none.lu` run
(`unsupported` before), on every host; `signal/text_zero.lu` is
`unsupported` (was `divergent(stdout)`, the ledger's last divergent
row; #76's lupin column), and runs on windows; and on windows alone
`signal/one_host.lu`, `signal/one_fault.lu`,
`process/exit_signal_lives.lu` and `process/wait_core_rows.lu` run,
since the host answers there before lupin's refusal. The two
`LUPIN_MIRROR_LAG` entries (`signal.ignore_one`, `signal.reset_one`,
wolf-interp#261) retire: both examples reach `exit(0)` on lupin, and
the table is empty again. 497 tests, 519 doc examples, 1,557 lane runs
ok and none mirror-lagged.

## 2026-10-20 — the resolver's value and the accounts' limit (wolf-std#4, #68) (#81)

No pin moves: wolf 0.2.33 (`85dab5d7`), lupin 0.1.54 (`0e536e8`).

**`std.net.Addr` (#4).** At wolf 0.2.33 no builtin turns a name into
addresses without dialling it: the prelude's twenty `net_*` names hold
none, `net_connect` resolves inside the dial with no deadline
(wolf-lang#217), and `net_fetch` is the s16 sandbox probe, `unsupported`
on all four machines. A resolver over today's builtins would be a DNS
client speaking for the host's, so std ships the VALUE a resolver will
answer, `net.Addr { version: int, text: str }` (an address and its IP
version, 4 or 6), and its doc names the bounded synchronous
`net_resolve(name, within_ms)` it waits on (asked of wolf-lang). The
version is an `int`, not an enum: no caller on any machine can name an
imported enum's variant at this pin, and lupin cannot match one. The
header gives name resolution its own "absent" bullet; `connect`'s doc
says its resolve has no deadline. #4 stays open until the builtin lands.

**`std.os.users`' limit, documented and measured (#68).**
The header says what the two files cannot see (macOS's directory
service, LDAP, NIS, SSSD, systemd's dynamic users), what that costs
`id`, `whoami`, `chown user:group`, `chgrp` and `groups`, and that the
future fix is a host account lookup builtin (asked of wolf-lang); every
reader's and lookup's doc says it answers from the file alone. No
signature or answer changes. `tests/os/users/directory_accounts.lu`
holds the limit on macOS (the host names the runner's uid through
`/usr/bin/id -un`; `/etc/passwd` answers `none` for it by id and by
name; `groups_of` misses groups the process holds) and prints a `SKIP:`
line naming why elsewhere.

**Rows.** `net/addr_shape.lu` (every lane) and
`os/users/directory_accounts.lu` (lupin `unsupported`: `os_uid` by
name; `run` on windows, where the host's `unsupported` row comes first).
497 tests, 519 doc examples (was 495 and 518).

## 2026-10-19 — std at wolf 0.2.33: the five calls' wrappers (#78)

**The pin.** wolf 0.2.32 -> **0.2.33** (`v0.2.33` at `85dab5d7`,
release 417610226; linux x86-64 `4f955e8d…`), from the release archives
by digest; lupin stays **0.1.54**, which resolves none of 0.2.33's five
new names (wolf-interp#261, #263). The data pin moves v0.2.32 -> v0.2.33
(`72de141f` -> `85dab5d7`, 661 -> 664 anchors: `os.signal.disp.one`,
`os.signal.exit`, `os.signal.gaps.note`; none removed). 0.2.33's archive
bundles this repository at `cceda63` (#71 + #75). Trunk's 484 tests
and 511 doc examples are green at the bare pin.

**One meaning's disposition (wolf-lang#789; spelling O1 owed).**
`signal.ignore_one(m)` and `signal.reset_one(m) -> () ! {invalid, io,
unsupported}` over `os_signal_ignore_one` / `os_signal_default_one`: one
meaning in the SENDING shape, a send-only one (`segment_fault()`) or a
host number (`host(n)`, the real-time range included), so a program can
ignore what it is about to send its own group. 0, `kill()` and `stop()`
are `invalid`. `ignore` and `reset` (sets of listenable meanings) are
unchanged. `exec`.

**The end by a signal (R2; E1 owed).** `process.exit_signal(m) -> () !
{invalid, unsupported}` over `os_exit_signal`, beside `process.exit`:
the default, an unblock and a raise on this thread; `128 + N` where the
process lives on (`resize()`: 156). The checked machine refuses it by
name. `exec`.

**The core (R3 = D; C1 owed).** `process.Status` and its accessors keep
every answer. The siblings are read beside them:
`process.wait_status_core(take ch) -> int ! {io}` (`-(256 + N)` for an
end that dumped core), `status_from_core(v)` (that end read as the end by
`N`, so `signal_of` and `shell_code` answer as for the released wait),
`dumped_core(v)`, and `process.poll_core() -> CoreChange ! {io}`,
`CoreChange { change: Change, core: bool }`. Which ends dump core is the
host's.

**#76.** `text_zero` leaves `signal/group_rows.lu` for
`signal/text_zero.lu`, which takes only the host's words for 0 (the
compiled tiers' `invalid` alternative retired); lupin 0.1.54 answers
`invalid` there, `divergent(stdout)` (wolf-interp#262). **#72**
`process.wait`'s doc block sits on `wait` again. **#73** ci.yml's
std-test comments no longer call windows advisory.

**Rows.** Eleven new: `signal/one_rows` (the shapes, every host),
`one_host` (ignore and reset by bit and by number, the first real-time
signal ignored and sent to the row itself), `one_fault` (the guard's two
faults; checked `unsupported` by name), `text_zero`,
`process/exit_signal_lives` (156), `status_core_rows` (pure, three
lanes), `wait_core_rows` (children that dump no core), `poll_core_none`,
and three comptime rows. lupin `unsupported` wherever a row names
one of the five; the two `std.signal` examples are mirror-lagged there
by the call they name. The live ends, the sent faults and the cores were
measured only inside throwaway containers (`docs/sc66-witness`, cores on
and off). std-test **495**, doc examples **518**.

## 2026-10-19 — `signal.text(0)` true at wolf 0.2.32 and 0.2.33 (#75)

**Why.** wolf-lang#789 (wolf-lang#787) makes `os_signal_text(0)` answer signal
0's words from wolf 0.2.33 (glibc `Unknown signal 0`, macOS `Unknown
signal: 0`, windows `unsupported`) where 0.2.32 and lupin 0.1.54
answer `invalid`, so #71's `dcf3e89` was red on its own gates under
the 0.2.33 candidate (r38's STOP): `signal/group_rows.lu`'s
`text_zero` on wolfc and native, and `signal.text`'s doc example.

**Rows.** `group_rows`' `text_zero` line stays and now prints
`text_zero=true` for exactly `invalid` (wolf 0.2.32, lupin 0.1.54, every
host) or this host's words for 0 (wolf 0.2.33: glibc's where
`text(kill())` is "Killed", macOS's where it is "Killed: 9",
`unsupported` where `text(kill())` is too); anything else is `false`.
`signal.text`'s example asks the words of two meanings, `invalid` on
both versions, and its rows say what 0 answers on each. No function
changes; the pins do not move (wolf 0.2.32, lupin 0.1.54). std-test
stays **484**, doc examples **511**.

## 2026-10-18 — std at wolf 0.2.32: the poll, the status, the groups (#71)

**The pin.** wolf 0.2.30 -> **0.2.32** (`v0.2.32` at `72de141f`; linux
x86-64 `4c37f9c5…`), from the release archives by digest; lupin stays
**0.1.54**, and wolf's `--version` names it as its pair again. 0.2.31
was never pinned here. The data pin moves v0.2.30 -> v0.2.32
(`1b37f368` -> `72de141f`, 648 -> 661 anchors, 13 added, none removed).
0.2.32's archive bundles this repository at `d37c911` (#70). Trunk's
475 tests and 497 doc examples are green at the bare pin; F-0151
predicted it before the archives were fetched.

**The poll and the status (wolf-interp#254; spellings S1–S2 owed).**
`process.Status` reads a child's change as exactly one of three kinds
that never meet: an exit (0..255, `is_exited`, `exit_code`), an end by
signal `N` (`-N`, `is_signalled`, `signal_of`) and a stop by `N`
(`256 + N`, `is_stopped`, `stopped_by`); a stop is never an exit.
`status_from` reads any status number (`wait_status`'s too) and
`shell_code` is `$?` (`128 + N` for an end or a stop). `process.poll()
-> Change ! {io}` looks at every child this program started without
waiting (`os_wait_poll`): `changed`, the `child`, its `status`, or,
when nothing changed, `live`, the children left. With `signal.listen`
and `signal.wait` on `signal.child()` it is the wait a trapped signal
cuts short. `exec`.

**The groups (wolf-interp#252).** `process.Group { id }`, from a job's
leader (`group_of`) or this process (`own_group`, `env`);
`signal.send_group(g, m)` and `signal.send_all(m)` (`exec`, R1);
`process.lead_group()` and `join_group(g)` move THIS process
(`os_set_pgid`, `exec`); `signal.last()`, `signal.realtime()` (a
`Realtime { first, last }`) and `signal.text(m)` read the host's table
and words (uncharged, R4, R5); `signal.host(n)` spells host signal `n`
as the meaning `-n`. `signal.send` is unchanged; its doc now names the
host numbers its builtin takes since 0.2.31. Spellings beyond R1's
(`group_of`, `own_group`, `join_group`, `Realtime`, `host`) are owed a
ruling (the PR's section 0).

**Rows.** Nine new: `process/status_kinds`, `poll_none` (every
machine), `poll_job` (a `/bin/sleep` the row starts as a group leader,
stopped, continued and killed by `send_group`; lupin `unsupported`,
windows by its `unsupported` start), `signal/group_rows` (the shapes),
`signal/host_rows`, `process/join_own_group`, and three comptime
refusals (E0701). `os_signal_last`, `realtime` and `text` are refused
at comptime by name, so they have no row. std-test 475 -> **484**; doc
examples 497 -> **511**. Container witness (`docs/sc64-witness/`): a
two-process job stopped, suspended, continued and ended through its
group, this process's group led and rejoined, and `kill -1`, on four
machines as root and as a user.

## 2026-10-17 — lupin 0.1.54, and one ledger row: `hkdf256_full` runs (#70)

**The pin.** lupin 0.1.53 -> **0.1.54** alone (`v0.1.54` at
wolf-interp `0e536e8`; linux x86-64 `175df238…`), from the release
archives by digest; wolf stays **0.2.30**, whose `--version` still
names lupin 0.1.53 as its pair (reported, never gated). lupin's pin key
stays at wolf-lang v0.2.24 (`294d626d`).

**The row.** wolf-interp#255's lupin runs
`x/crypto/sha2/wycheproof_hkdf256_full.lu` to `exit(0)` inside its
50,000,000-step budget, so its lupin cell moves `unsupported` ->
**`run`** (`6550ed6`'s word, true from lupin 0.1.14 to 0.1.53, retires).
r36 found it; F-0150 predicted the bare pin red on that row alone, and
it was. `wycheproof_hkdf384_full` and `wycheproof_hkdf512_full` stay
`unsupported` at the step budget (re-measured by hand, twice each). No
function, test or other row changes. std-test 475, doc examples 497.

## 2026-10-15 — the fd-and-signal wait is `signal.wait_fd` (#69)

**Decided** on #67's T1–T3: `term.size` (T1) and `term.chars` with
`chars_from` and `char_disabled` (T2) stand as implemented; **T3
moves**: the wait on a descriptor and a signal set is
**`signal.wait_fd(f, set)`** in `std.signal` (the family rule;
any readable descriptor serves, not only a terminal). Same rows, same
answer, same capability (`exec`); `std.signal` now imports `std.fs` for
the `File` it takes. **Breaking:** `term.wait_input`, shipped in #67
and in no release's bundled std, is removed; a program naming it is
E0301 (`tests/term/wait_input_gone.lu`). Its rows moved with it
(`signal/wait_fd_shape`, `signal/wait_fd_ready`,
`signal/comptime_refuses_wait_fd`), and the pty witness waits through
the new name (green on five machines, plain and under
`taskset -c 0-3`). std-test 474 -> 475; doc examples 497.

## 2026-10-15 — std at wolf 0.2.30 / lupin 0.1.53: who a process runs as, a file's owner, and what a line editor asks of the terminal (#67)

**The pin.** wolf 0.2.29 -> **0.2.30** and lupin 0.1.52 -> **0.1.53**,
from the release archives by digest (`vendor/tools.toml`; linux x86-64
`4e55b39e…` and `5db55332…`). lupin's pin key stays at wolf-lang v0.2.24
(`294d626d`), now six releases behind. The data pin moves v0.2.29 ->
v0.2.30 (`6ffe7c6` -> `1b37f368`, +8 anchors, none removed:
`os.fs.owner`, `os.proc.ids`, `os.proc.ids.note`, `os.proc.ids.set`,
`os.signal.wait.fd`, `os.term.chars`, `os.term.editor.note`,
`os.term.size`). 0.2.30's archive bundles this repository at `fd6bcdc`
(#66). Trunk's 460 tests and 481 doc examples are green at the bare
pin. F-0148 predicted it before the archives were fetched.

**Who a process runs as, and a file's owner (wolf-interp#244).** This
carries draft #65's six commits onto the pin (superseding it):
`env.uid`, `euid`, `gid`, `egid`, `groups` (`env`); `fs.set_owner`,
`set_link_owner`, `set_file_owner` and `owner_keep` (`fs`);
`process.set_ids`, the permanent drop, whole or the process ends
(`exec`); and `std.os.users`, a pure reader of `passwd(5)` and
`group(5)` lines. Spellings S1–S4 as ruled (#78). The rows now conform
to the pinned clauses; two comptime refusals added (`env.uid`,
`fs.set_owner`, E0701). `os_set_ids` has no comptime row: its `List`
argument cannot be built at comptime, so the call is `unsupported`
there before the sandbox is asked.

**What a line editor asks of the terminal (wolf-interp#242).** In
`std.term`, beside #66's `flow` and `extended`:

- `term.size(tty) -> Size` (`rows`, `columns`; 0 for a size never
  told), over `os_term_size`;
- `term.chars(tty) -> Chars`, the twelve special characters by name
  (`erase` … `discard`, -1 = `term.char_disabled()` for one that is
  disabled), over `os_term_chars`; `term.chars_from(list)` is the pure
  mapping;
- `term.wait_input(tty, set) -> int`, a meaning from `set` or 0 when
  `tty` has input, nothing read, over `os_signal_wait_fd` (`exec`).

**Their spellings are a ruling owed (T1–T3)**, each implemented as
recommended in its own commit. lupin answers `wait_input`'s shape rows
and declines the three calls by name. `raw`'s doc now says
it clears `flow` and `extended`.

**Witnesses.** `docs/sc62-witness/`: on a pty (`pty.py`), size, chars
and both ends of the wait on five machines (the native and release
binaries, `conform-run --checked`, `--native`, `--release`), the same
under `taskset -c 0-3`, red with a planted rows/columns swap; lupin
refuses each call by name. In throwaway `--network none` containers
(`ids-container.sh`), as root and as user 1000, the owner calls and the
drop on four machines; nothing on the host changes owner.

**Counts.** std-test 460 -> **474** (#65's six rows, two comptime
refusals, six `term/` rows), doc examples 481 -> **497**.

## 2026-10-15 — std.term keeps flow and extended (before wolf 0.2.30) (#66)

**The defect, owed.** wolf 0.2.30 carries wolf-interp#242:
`[os.term.mode]` gains bit 3 `FLOW` (8, `IXON`) and bit 4 `EXTENDED`
(16, `IEXTEN`), and a mode without them turns flow control and extended
input off. `std.term.Mode` had three flags and `pack`/`unpack` dropped
bits 3 and 4, so a program that saved its mode through `std.term` and
set it back turned `IXON` and `IEXTEN` off on 0.2.30. Measured on a pty
(`docs/sc61-witness/`): at trunk `9e5bd6b` under a 0.2.30 candidate
(wolf-lang `6655e873`) the round trip leaves `-ixon -iexten` on every
machine; under 0.2.29 it is exact.

- **`Mode` gains `flow: bool` and `extended: bool`.** `unpack` reads
  bits 3 and 4, `pack` writes them: `pack(unpack(v)) == v` for every
  mode the runtime reports (`tests/term/round_trip.lu`, 16,416 modes).
  On 0.2.29 the runtime never reports the two (`mode` answers both
  `false`), so a round trip writes neither, and a hand-built `Mode`
  with either on is `invalid` there (measured).
- **`raw` clears `flow` and `extended`** (ruling owed, R1, its own
  commit): as `cfmakeraw(3)`, so an editor in raw mode receives Ctrl-S,
  Ctrl-Q, Ctrl-V and Ctrl-O as keys. On 0.2.29 the runtime cannot clear
  them and they stay as found. The alternative keeps them as `m` has
  them.
- **Breaking for a `Mode` literal**: a struct literal must now name the
  two fields. No caller outside this repository builds one (pelt calls
  the builtins directly; lobo and boreutils do not use `std.term`).
- `tests/term/rows.lu`: raw's packed mode stays 260 with flow and
  extended on in the input; a new line asserts raw clears both.

## 2026-10-13 — std at wolf 0.2.29 / lupin 0.1.52: every signal by name, and this process's ids (#64)

**The pin.** wolf 0.2.28 -> **0.2.29** and lupin 0.1.51 -> **0.1.52**,
from the release archives by digest (`vendor/tools.toml`; linux x86-64
`ae466e85…` and `f5194b74…`). lupin's pin key stays at wolf-lang v0.2.24
(`294d626d`), now five releases behind. The data pin moves v0.2.28 ->
v0.2.29 (`f71ece8` -> `6ffe7c6`, +6 anchors, none removed:
`os.proc.self`, `os.signal.ignored`, `os.signal.number`,
`os.signal.send`, `os.signal.set.stable`, `os.signal.shell.note`).
F-0146 predicted it before the archives were fetched; the measurements
sit beside it. 0.2.29's archive bundles this repository at `d7c2968`
(#63) as its `std/`; the rig still stages its own.

**Trunk's 449 tests at the pin: one red, the one 0.2.29 shipped with.**
`tests/signal/rows.lu` used 512 as "a bit outside the meanings"; wolf
0.2.29 (wolf-interp#238) made 512 `USER`, so its `signal.reset(512)`
reset `SIGUSR1` and answered ok, and lupin 0.1.52 declined the
disposition by name. The row now uses **2^62**: `[os.signal.set]`
publishes bits 0..27, a new meaning takes the lowest unpublished bit
(`[os.signal.set.stable]`), and bit 62 is the last that rule can reach.
A second reset holds it beside a listenable meaning. No ledger word
moved for any existing row.

**A signal's bit is permanent, and `std.signal` is where the bits
live.** `[os.signal.set.stable]` (new in 0.2.29): a published meaning
keeps its bit forever and a program names meanings, never bits or host
numbers. `std.signal`'s header says so, and its meaning functions are
the one table in `std/` that writes a bit.

- **Eleven more listenable meanings**, the table's names: `user()`
  (`SIGUSR1`), `alarm()`, `broken_pipe()`, `abort()`, `continued()`
  (`SIGCONT`; `continue` is a keyword), `resize()` (`SIGWINCH`),
  `urgent()`, `virtual_alarm()`, `profile_alarm()`, `cpu_limit()`,
  `file_limit()`. With the first nine, every signal POSIX lets a
  program catch: `listen`, `wait`, `poll`, `ignore`, `reset` and `raise`
  take any of the twenty.
- **Eight send-only meanings**: `kill()`, `stop()`, `segment_fault()`,
  `bus_error()`, `arithmetic()`, `illegal()`, `breakpoint()`,
  `bad_syscall()`. `send` and `number` take them; a set that holds one
  is `io`.
- **One shape rule** (the builtins', stated in the header): an empty
  set, or one holding any bit that is not a listenable meaning, is `io`
  from every set-taking call and nothing changes.
- **`signal.send(pid, meaning)`** — `kill(2)` for one process; a
  meaning of 0 asks "is there such a process, and may I signal it".
  Rows `invalid` (the shape, first, on every host), `unsupported`
  (windows), `not_found`, `denied`, `io`. Capability `exec`.
- **`signal.number(meaning)`** — the number THIS host gives a meaning
  (`kill -l`, `trap … 13`, `128 + N`); `invalid` for anything but one
  meaning, `unsupported` on windows. No capability.
- **`signal.ignored()`** — the listenable meanings this process ignores
  now; read first, what it was started ignoring (`trap`, `nohup`).
  `unsupported` on windows. Capability `env`.
- **`env.pid()`** and **`env.ppid()`** — this process's id and its
  parent's (`$$`, `$PPID`); `ppid` is `unsupported` on windows.
  Capability `env`. `process.pid` stays a child's id.
- **Spellings are proposed, not ruled** (the PR's first section):
  `continued`, `env.pid`/`env.ppid` rather than `std.process`,
  `signal.send`, and whether the eight send-only meanings have names.
  Each is in a commit of its own.
- **lupin 0.1.52 serves `env.pid`, `env.ppid`, `signal.number` and
  every shape row; it refuses a well-formed `signal.send` and
  `signal.ignored` by name** (no host call without `unsafe`),
  and it never listens. Their rows are `unsupported` on lupin.
- A `comptime fn` that calls `os_signal_send` or `os_pid` is E0701
 , each witnessed by a row; `os_signal_number` at comptime is
  refused by name.

## 2026-10-12 — std at wolf 0.2.28 / lupin 0.1.51, with the calls that change a file (#63)

**The pin.** wolf 0.2.27 -> **0.2.28** and lupin 0.1.50 -> **0.1.51**,
from the release archives by digest (`vendor/tools.toml`; linux x86-64
`3215f321…` and `d8f62dd1…`). lupin's pin key stays at wolf-lang v0.2.24
(`294d626d`), now four releases behind. The data pin moves v0.2.27 ->
v0.2.28 (`0ddda6b` -> `f71ece8`, +11 anchors, none removed; the vendored
conformance clause takes wolf-lang#657's `[exec.checked.*]` text). F-0145
predicted it before the archives were unpacked; the measurements sit
beside it. 0.2.28's archive bundles this repository at `98e1b7b` (#61)
as its `std/`; the rig still stages its own.

**Trunk's 442 tests at the pin: one row moved, the right way.** The
checked machine runs tasks from 0.2.28 (wolf-lang wolf-lang#657), so
`mem/budget/breach_is_a_row.lu` — whose budget containment IS a proc —
runs there to `exit(0)` with the bytes lupin and native print, where the
ledger said the machine declined it. Its checked column moves to `run`,
in its own commit, with the record. Nothing else moved: no prelude name
is shadowed, none of 0.2.28's new E1010 shapes is in this tree, and
release answers as native on 441 of 442 (`list/sort_by_tier.lu` is
refused by name on release, as before).

**`std.fs` and `std.env`: the calls that change a file** (wolf-std#62,
wolf-lang wolf-interp#236, #346, #698, #699, #700, #702, #704; the std
spellings, each as implemented). Each wrapper is one builtin.

- **`fs.set_mode(path, mode)`** — `chmod`: the permission, set-id and
  sticky bits become exactly `mode` (`0..=0o7777`), following a link.
- **`fs.create_private(path)`** — a new file, exclusive, `0o600` from
  its first instant (wolf-std#5): no moment at which a key is readable.
  **`fs.create_with_mode(path, mode)`** and **`fs.create_dir_mode(path,
  mode)`** — `create` and `create_dir` with the permission bits the
  creation uses (`0..=0o777`, less the umask).
- **`fs.symlink(target, path)`** stores `target` verbatim, as
  `fs.read_link` reads it back; **`fs.link(existing, path)`** makes a
  second name and never replaces.
- **`fs.Time`**, built by **`fs.time(s, ns)`**, **`fs.time_now()`** and
  **`fs.time_keep()`**, and **`fs.set_times(path, atime, mtime)`** /
  **`fs.set_link_times(path, atime, mtime)`** (a link's own, `touch
  -h`): one call sets both times, one and keeps the other, or stamps the
  host's now; no caller writes the builtin's `-1`/`-2`.
- **`fs.truncate(mut f, len)`** — the file behind a handle becomes
  exactly `len` bytes; the offset does not move.
- **`env.umask(mask)`** sets the process's file mode creation mask and
  answers the one it replaced (reading it is two calls). The mask is the
  process's — every task's and every child's — and on the checked machine
  it is the real one.
- **Every call judges its arguments first** (`invalid`, the same on
  every host), then answers `unsupported` by name where the host has no
  such operation: on windows `set_mode`, the three moded creations,
  `symlink` and `umask`; `link`, the times and `truncate` are served
  there. The seven `fs` builtins charge `fs` and `os_umask` charges
  `env`; a `comptime fn` that calls `fs_set_mode` or `os_umask` is E0701
 , each witnessed by a row.
- **lupin 0.1.51 serves the seven `fs` calls but two**: it refuses
  `env.umask` and `fs.set_link_times` by name (no host call without
  `unsafe`). Their rows are `unsupported` on lupin.

**Tests.** Seven new rows. #62's four — `fs/change_rows`,
`fs/link_truncate_times`, `fs/mode_symlink` and `env/umask_swap` — now
conform to the clauses the data pin publishes (`os.fs.mode`,
`create.mode`, `symlink`, `link`, `times`, `truncate`, `umask`); and
what #62 left to this pin: `env/comptime_refuses_umask` and
`fs/comptime_refuses_set_mode` (E0701 on the compilers) and
`fs/link_own_times`, which reaches lupin's second refusal. 449 tests;
doc-examples 477 blocks.

**Two windows answers, found by CI.** `fs/link_truncate_times` truncated
an `fs.open_append` handle and exited 1 on every windows lane: a handle
that may only append is one windows will not let set a length (inferred
from `[os.fs.truncate]` and the doc example that passes there; the rig
does not print the failing stdout). It now truncates a handle from
`fs.create`, with the same output. Use a write handle with
`fs.truncate` on windows. And on windows lupin runs
`fs/link_own_times`: with no unprivileged link the row sets the file's
own times, which lupin serves (the ledger's third host-scoped cell).

## 2026-10-11 — std at wolf 0.2.27 / lupin 0.1.50, with stat, exec, signals and the terminal (#61)

**The pin.** wolf 0.2.26 -> **0.2.27** and lupin 0.1.49 -> **0.1.50**,
from the release archives by digest (`vendor/tools.toml`; linux x86-64
`5e17eebe…` and `e2867a35…`). lupin's pin key stays at wolf-lang v0.2.24
(`294d626d`), now three releases behind. The data pin moves v0.2.26 ->
v0.2.27 (`89dc139` -> `0ddda6b`, +16 anchors, none removed). F-0144
predicted it before the archives were unpacked; the measurements sit
beside it.

**The archive ships a std, and this repository does not read it.** From
0.2.27 the wolf archive carries wolf-std (`87ba162`, #58) as `std/`
beside the binary and the compiler reads it when nothing names a root.
The rig stages this checkout's `std/` and passes `--std-root` on every
invocation, so its answers are this tree's; CI removes the bundled copy
after unpacking so nothing can fall back to it. The gates answer the
same with the copy left in place.

**Trunk's 433 tests at the pin: one row moved.**
`x/json/dom_typed_reads.lu` exits 33 on lupin, wolfc and native: its
rows 33 and 34 held the first-wins reading of a repeated json name, and
every machine is last-wins from this pin on. wolf-interp#225's commits below flip
the rows. Nothing else moved; release answers as native on 432 of the
433 (`list/sort_by_tier.lu` is refused by name on release, as before).

Four waiting changes land on the pin, each written against a
development build of its compiler lane and green here on the published
archives:

**`std.fs`: the full stat record, `lstat`, `read_link`, `entries`**
(wolf-std#57, wolf-lang wolf-interp#218, #625, #626).
`std.fs` names wolf-lang wolf-interp#218's four builtins. **`fs.Info`** is the
twenty-word record (kind with links, fifos, sockets and devices told
apart; size; `modified_ms`; the `have` mask; mode, nlink, uid, gid,
blocks, dev, ino, rdev; access, modification, change and birth times as
seconds and nanoseconds); **`fs.stat(path)`** follows a final link and
**`fs.lstat(path)`** answers the link itself; **`fs.answered(info,
word)`** reads the mask, so a program tells a word the host refused
(windows: mode, owner, identity, ctime) from a zero. **`fs.read_link`**
answers a link's target as bytes (`invalid` on a non-link).
**`fs.Entry`** and **`fs.entries(path)`** list a directory in the
host's own order, each entry its own kind and its name's bytes, so a
name that is not UTF-8 is listed rather than failing the listing.
`fs.Stat` and `fs.read_dir` are unchanged.

**`std.env.unset` and `std.process.exec`** (wolf-std#60, wolf-lang
wolf-interp#224, #534).

- **`env.unset(name) -> () ! {invalid}`** removes a variable: `get` is
  `missing` after it, `has` false, a child started later does not
  receive it; absent is not an error; `set`'s names are `invalid`. It
  leaves the module's "reviewed contracts, blocked" list, where it sat
  because no builtin could remove a variable and `set(name, "")` is a
  different operation.
- **`process.exec(c, env) -> () ! {unsupported, invalid, not_found,
  denied, io}`** replaces this program with `c`: its whole argv
  (element 0 the program and its name), `env` as the new program's
  entire environment (`env.vars()` keeps the current one), and `c`'s
  descriptor map applied to this process — with one difference from
  `start`, stated on the function: an unmapped 0, 1 and 2 stay this
  process's own. On success it does not return.

**`std.signal`, `std.term`, and jobs in `std.process`** (wolf-std#56,
wolf-lang wolf-interp#217, #622).

- **`std.signal`** (new): the nine meanings by name (`interrupt()` is
  Ctrl-C), `listen`, `wait`, `poll` (never waits; 0 for none yet),
  `ignore`, `reset` (the host default) and `raise`. No handler, ever: a
  disposition is default, ignored or an event.
- **`std.term`** (new): `Mode { canonical, echo, signals, min, time }`
  with `pack`/`unpack`, `mode`, `set_mode` and `raw`; `foreground`,
  `set_foreground` and `group` for job control.
- **`std.process`**: `start_job(c, group, defaults)` and
  `start_foreground(c, group, tty, defaults)` (a process group, the
  terminal handed before the program runs, meanings set back to default
  in the child), `pid`, `wait_status` (`-N` for a death by signal N) and
  `killed_by`.

**`std.x.json` reads a repeated key last-wins** (wolf-std#59, wolf-lang
wolf-interp#225, #124). A JSON object is a map: one member per name,
at the position of its first appearance, holding its last value, and
`len` counts names. `get` on `{"a": 1, "a": 2}` at `"a"` was `1` and
is `2`; `len` of that object was 2 and is 1. `std.json.parse` always
read it this way, so the two read surfaces now agree, and both module
headers say so. F-0088 is resolved.

**Tests.** Nine new rows: `fs/stat_record`, `fs/entries_listing`,
`env/unset_round_trip`, `env/comptime_refuses_unset`,
`process/exec_rows`, `signal/rows`, `signal/comptime_refuses_poll`,
`term/rows`, `process/job_rows`. The seven that run conform to the
clauses the data pin now publishes. 442 tests; doc-examples 464 blocks.

## 2026-10-09 — std at wolf 0.2.26 / lupin 0.1.49, with wolf-interp#213's wrappers (#58)

**The pin.** wolf 0.2.25 -> **0.2.26** and lupin 0.1.48 -> **0.1.49**,
from the release archives by digest (`vendor/tools.toml`; linux x86-64
`05acdc5e…` and `84911a35…`). lupin's pin key stays at wolf-lang v0.2.24
(`294d626d`), now two releases behind. The data pin moves v0.2.25 ->
v0.2.26 (`6710f9e` -> `89dc139`, +12 anchors, none removed). F-0143
predicted it before the archives were unpacked; the measurements sit
beside it.

**Trunk's 423 tests: no word moved, no binary moved.** The ten new
prelude names shadow nothing here (`never` is exempt). Built by 0.2.25
and 0.2.26 with one runtime archive and stripped of debug info, 0 of 393
native and 0 of 392 release binaries differ.

**wolf-interp#213's std half lands here** (wolf-std#53, rebased from #51's base;
it needed the builtins this pin carries):

- **`std.process`**: a `Command` carries a descriptor map, built with
  `set_stdin`, `set_stdout`, `set_stderr`, `set_fd(mut c, child, f)` and
  `close_fd(mut c, child)`; naming a descriptor again replaces it. `pipe()`
  answers a `Pipe { read, write }` of two `std.fs` files. `start` and `run`
  delegate to `os_spawn_fds` when the command is mapped and gain the rows
  `unsupported` (windows places no map) and `invalid` (a child descriptor
  outside 0..255). `start_with` answers `unsupported` for a mapped command.
  Capture is a map plus a pipe; there is still no shell and no string is
  parsed. The module doc's claim that a child "can read this program's
  input" is corrected: an unmapped child's stdin is the null device.
- **`std.env`**: `cwd()` and `set_cwd(path)` land together (F-0067).
- **`std.io`**: `is_terminal(f: fs.File) -> bool ! {io}`.
- Tests: `process/{pipe_round_trip,map_rows,close_fd_row,
  comptime_refuses_pipe}`, `env/{cwd_round_trip,comptime_refuses_chdir}`,
  `io/{is_terminal_rows,comptime_refuses_isatty}`.
- **The capability categories**: `env.set_cwd` is `env` and `process.pipe`
  is `exec` (the docs said `io`); `io.is_terminal` stays `io`. The two
  comptime witnesses say so, and the rows conform to `os.proc.fds`,
  `os.proc.pipe`, `os.fs.chdir` and `os.fs.isatty`.
- **One windows cell.** `process/close_fd_row.lu` runs on lupin on
  windows (`lupin-windows = "run"`): `[os.proc.fds]` refuses a map by host
  before lupin refuses the close.

**wolf-std#52.** `fs.stdin()`/`stdout()`/`stderr()` serve `read`,
`read_chunk`, `write` and `write_chunk` from 0.2.26 (`[os.fs.std]`); the
doc says so, and `fs/std_bytes_rows.lu` writes descriptor 1 between two
`print`s and reads descriptor 0 to `eof`.

**wolf-std#54.** `map.has` asks the index read and allocates nothing (it
built a list of every entry per call). `map/has_allocates_nothing.lu`
holds a region's ledger at zero; the old body reds it on wolfc and native.
lupin does not charge `pairs()` to a region at all (wolf-interp#220).

**A planted break, seen red.** The old `has` body back in place reds
`std-test` on that row on ubuntu and macOS (run 37980674075, `ee69d30`,
reverted in `fa88f48`).

## 2026-10-07 — std at wolf 0.2.25 / lupin 0.1.48 (#55)

**The pin.** wolf 0.2.23 -> **0.2.25** and lupin 0.1.46 -> **0.1.48**,
two releases each (no 0.2.24 bump landed here). Both come from the
release archives by digest (`vendor/tools.toml`, `b54133f`; linux x86-64
`9d91f533…` and `81cfd77a…`). lupin's pin key moves to wolf-lang v0.2.24
(`294d626d`) for the first time since #50. The data pin moves
v0.2.23 -> v0.2.25 (`8edac3e` -> `6710f9e`, +9 anchors, none removed,
`06beb2d`). F-0142 (`6467ab1`) predicted all of it before the archives
were unpacked, and the measurements sit beside it.

**The ledger, re-counted: no word moved,** as predicted. No .lu file
declares a module binding (#585), a raw pointer (row L4, #598), an
atomic or anything named `fence`. lupin 0.1.48's slowest rows take the
same time as 0.1.46's.

**Binaries change; answers do not.** 0.2.25 reloads foreign memory after
a call (wolf-lang#607). 157 native and 38 release test binaries change, exactly
the set wolf-lang#607 named. Each changes by added loads only. Every build whose bytes changed (431,
including every native one) gives the same verdict and stdout under
0.2.24 and 0.2.25. 0.2.24 changes no binary. Compare native binaries across
releases with debug info stripped: the DWARF producer string carries the
compiler's version.

**A planted break, seen red.** Bumping lupin's version without its pin
key reds `doctor` on all three CI hosts (run 37700512991, `0ba3b6e`,
reverted in `cccfda7`).

## 2026-10-04 — std at wolf 0.2.23 / lupin 0.1.46 (#51)

**The pin.** wolf 0.2.22 -> **0.2.23** and lupin 0.1.45 -> **0.1.46**,
both from the release archives by digest (`vendor/tools.toml`, `b252b0d`;
linux x86-64 `6f505eb5…` and `d13a0379…`). The data pin moves with
them, v0.2.22 -> v0.2.23 (`8e36bc1` -> `8edac3e`, +17 anchors, none
removed, `49d0c71`). Predicted before the archives were unpacked
(F-0141, `b410a44`) and measured beside it.

**Renamed: `errors.offset_of` -> `errors.byte_offset`** (`27e0eac`).
0.2.23's prelude gains `offset_of` (wolf-lang#573), and a module item with a
prelude name shadows it (W0304, an error under `--deny-warnings`). A
caller of `errors.offset_of` must follow the rename.

**The ledger, re-counted: no word moved,** as predicted, with every
candidate named in F-0141 (the two std tails end in `return`
and `?`; nothing in std uses module state, raw pointers, attributes,
`errdefer` or a row-annotated binding).

**Module `const`: not yet.** A `pub const` read from an importer is
`unsupported` on the checked and native lanes at 0.2.23
(wolf-lang#579), so `math.int_max()`/`int_min()` stay functions
(F-0025).

**The rig.** A cross-lane stdout DIVERGENCE, a moved `divergent(stdout)`
row and a hash-only record now print the bytes or say why they cannot
(`c78510c`). The directive mismatch already printed them since
`cefb89c`; F-0140's premise that it did not is corrected in F-0141.

## 2026-10-03 — std at wolf 0.2.22 / lupin 0.1.45, with #48's offset calls and the standard streams (#50)

**The pin.** wolf 0.2.16 -> **0.2.22** and lupin 0.1.38 -> **0.1.45**,
both from the release archives by digest (`vendor/tools.toml`, `eeea3fa`;
linux x86-64 `df0f2fea…` and `907cfb1a…`). The data pin moves with
them, v0.2.15 -> v0.2.22 (`2e4ca76` -> `8e36bc1`, +45 anchors, none
removed, `f188467`). Predicted before the
archives were unpacked (F-0140, `14c49e3`) and measured beside it.

**Carried: wolf-std#48** (#48's std half, its eight commits kept as
they were authored, head `791c2cad`): `fs.seek`, `fs.seek_by`,
`fs.seek_end`, `fs.tell` and `fs.read_at`, and `fs.stdin()`,
`fs.stdout()`, `fs.stderr()` as `File`s, over wolf-lang #48's
`fs_seek`/`fs_tell`/`fs_read_at` and `[os.fs.std]`. Its three tests
cite the #48 clause anchors now that the data pin vendors them
(`0038484`) and run on all three lanes.

**The ledger, re-counted.** One word moved on every host:
`testing/assert_msg_holds.lu` native `unsupported` -> `run` (wolf-lang#539's
assert message, wolf-std#49; `0550326`). One cell is host-scoped:
`fs/std_handles.lu` lupin is `unsupported` on windows, where
`[os.fs.std]` has lupin decline the offset calls on 0..2 by name
(`7dc13a1`, observed in CI run 37161453649). The rig learned the
spelling for that, `<lane>-windows` (`d91c91a`, CONTRIBUTING `c6d596d`).
One answer F-0140 missed: on macOS a positional read of stderr (a
write-only pipe end) answers `io` on every machine, where
`[os.fs.read_at]` says `unseekable`. Filed as wolf-lang#566 and
wolf-interp#187; `fs/std_handles` accepts either tag on that one line
(`4f49852`).

**Nothing in `std/` changed for the new compiler.** No std site is
refused by 0.2.17-0.2.22's new rules (E0415, E0611, E0816, E0817,
E1010 for a `for` piece, the narrowing cast); every cast in the crypto
modules was already masked into range.

## 2026-09-15 — the combinators, std's half: nine functions on `[type.comb.set]`, two upstream bugs, and `sorted` named where it is missing (#43)

wolf-lang#390 ruled `par` stays (option 1). wolf-lang#409's clauses
(`[type.method]`, `[type.comb]`, wolf-lang `4c046f15`) make `xs.map(f)`
the free call `list.map(xs, f)` and assign the combinator set to std.
`par` is the language's builtin and is not written here. The pin is
unchanged (wolf 0.2.14 / lupin 0.1.36).

**Written, each predicted before its body** (`28a50e0`, `093796b`), and
each run / run / run unless stated: `map` (`415c611`), `filter` (`c1f1a63`),
`fold` (`7df0365`), `sum` over `List[int]` with its overflow trap
(`9a54f73`), `enumerate` (`55fcd9a`), `zip` (`dea21c7`), `sort_by`
(`1e5f791`, strict `less` at `b31f765`), `sorted_by` (`152ea98`), and
`std.range.collect` over `range[int]` and `range[char]` (`9450c31`;
the char row is lupin `unsupported`, where 0.1.36 declines the char
range). Parameters and costs follow the clause: `keep` (`7362666`),
`step` (`cf5e491`), `zip[T, U](xs, ys)` (`f6eb721`), anchors and costs
cited (`5f0a075`). Fenced examples come back for the tier: a std fn value
crosses the module boundary on all three lanes now (F-0085's refusal is
gone), and a lambda example is checked `unsupported` only.

**`sorted` ships on #40's merge** (F-0135). While trunk was `073aa19`
it was written and withheld (`e8b8b72`), because `use std.cmp` in
`std.list` darkened every importer on the native rung. #40 landed as
`42d42b9`, #43 rebased onto it, and `sorted` goes in at run /
unsupported / run with `map_tier` and `sort_by_tier` three-lane as the
importer controls. It repeats `sort_by`'s merge in a private `sort_ord`
because a generic fn is not a fn value at this pin, and the checked
machine declines that one body ("trait dispatch on a non-nominal
receiver", wolf-lang#402).

**Findings.** F-0133 (`0dbb5f5`): `List[(int, T)]()` is declined at
resolve on both compiler rungs, eagerly, for every importer, while the
list literal is lupin `E0201` at parse; `enumerate`/`zip` build through a
private `fresh[U]()` (wolf-lang#349, commented). F-0134 (`fbe2ad0`): a
silent wrong answer on the checked machine, where a fn-typed parameter
named like a top-level fn calls the top-level fn (wolf-lang#400). F-0135:
`sorted`'s costs (wolf-lang#402).

**Written for two rules this pin cannot see.** wolf-lang#401 landed
`[mem.tier0.mode.read]`'s enforced paragraph on wolf-lang trunk
(`4b56441`, wolf-lang#366, shipping in 0.2.15): a value moved out of a
`read` parameter is LENT, may not outlive the activation, and a type
parameter always counts as able to reach shared storage. Every
combinator here takes a `read` receiver and returns a fresh collection.
The store that makes them legal is `push`'s own, which that clause
explicitly leaves to wolf-lang#385 — **ruled option 3** (lane wolf-lang#410,
unreleased): `push` copies a non-`Copy` element by default, deeply on
the native tiers (wolf-lang#384, `[mem.tier0.move.3]`). So `filter`,
`enumerate`, `zip`, `sorted_by` and `range.collect` write plain `push`
and say in their cost lines whose copy it is; an explicit `copy` would
buy a second one (it was written that way at `2f5b6eb` and reverted at
`528e7c9` when the ruling arrived). `map` owns its element — it stores
`f`'s return, not an element of `xs` — so option 3's fast path
`push(take f(x))` is its spelling, and it is NOT written: at 0.2.14 a
written mode on `push` is `E1007` on both compiler rungs, a static
refusal of the whole module (F-0136). `sort_by` needs neither, its
receiver being `mut`. Nothing here is added to wolf-std#39's 70 sites.

**The mirror-lag word is keyed by the call now** (F-0137, wolf-std#37).
#40's entry was keyed by module, which was true until `range.collect`
became the first `std.range` example the reference machine RUNS; the
gate then called a new running block "the mirror moved" on all three
hosts. One entry per example, the shape `LUPIN_TIER_WAIVERS` already
had, so each retires on the release that runs its own block.

**Doc truth.** The first gauntlet redded two #43 examples on all three
lanes (`sc50-ci-1.log`): §4 classifies a line by its text, so a lambda
holding `==` in a `let` or `for` line became `if let …` / `if for …`.
Every comparison now rides an assertion line (`ac81cca`), and the
combinators header says so. `std.sort.sort_by` names its running sibling
(`c536e6e`); the `BLOCKED(c05)` comment retires (`58bd1d5`).
## 2026-09-15 — the operator bridge gets its native rung back, and doc-examples learns the mirror-lag word (#40)

Pins unchanged: wolf 0.2.14 (`30731a6`), lupin 0.1.36 (`a7f517e`),
whole archive pair by digest (`80407e31…`, `41f21002…`).

### wolf-std#31, option 3 — Ordering's `Eq` and `Ord` as nested matches

Both impls in `std/cmp/cmp.lu` are nested matches now, arm for arm the
same (`8c45895`), so no product pattern refuses the native rung on
std.cmp's importers. The 40 ledger rows flipped in `08416ff`.

**Predicted before the edit** (from each row's baseline refusal
sentence and span), **then measured**:

| prediction | predicted | measured |
|---|---|---|
| rows that move | 40 native `unsupported` -> `run`: testing 10, map 6, cmp 6, sort 5, search 5, x/* 4, ops 3, rand 1 (every row refused at `@8506..8510`) | **the same 40**, empty diff; std-test's only reds before the flip were those 40, `observed run (deeper)` |
| everything else | the 13 other native refusals stay (pool 3, json 9, `testing/assert_msg_holds`); lupin and wolfc unchanged on 407 | **as predicted**: no other red, no directive mismatch, nothing shallower |
| std-test summary | conservatism ledger 180 -> 140; mirror-lag rows 2 | **140; 2** |
| doc-example blocks | 38 native `unsupported` -> `exit(0)` (cmp 2, map 13, ops 6, search 10, sort 7), not the "one block" #35 and #38 priced; the other 28 stay | **38 -> `exit(0)`; the same 28 stay** (json 26, pool 2) |
| `cmp/ordering_exhaustive.lu` | `run` on all three lanes | **`run` on all three** |

The operator bridge's two oldest witnesses, `ops/dispatch_tier` and
`ops/div_zero_trap`, run natively again. `impl Ord for bool` keeps its
product pattern: its arms are bool literals. The std.range ledger block
note said `mirror-lag(E0301)`, which #38 wrote before the measurement.
It now says what the rows always said: `unsupported`, declined by name.

### wolf-std#37 — `doc-examples` has the mirror-lag word (F-0131 closed)

`LUPIN_MIRROR_LAG` in `xtask/src/doc_examples.rs` (`f746a24`) is
`(module, refusal, issue)`. The refusal is a code, which demands
`fail(<code>)` exactly, or a by-name sentence, which demands
`unsupported` carrying it. `Record` now reads `x-unsupported` /
`x-unsupported-construct` (`a79b75a`). A heal or a different refusal
is red, an entry that never fired is red, a compiler lane must still
reach `exit(0)`, and `selftest` reds an entry whose module has no
fence. The carrier is `std.range`: its four examples are fenced.

| prediction | predicted | measured |
|---|---|---|
| lupin on a std.range example | `unsupported`, "a range has no member `start`" (by name, not `fail`) | **`unsupported` at `resolve`, `x-unsupported`: that sentence** |
| fences, empty list | exactly 4 reds, all `[lupin]` on `std/range` | **4 `DOC BUG`, `range.lu:{64,81,100,122} [lupin]`; wolfc and native `exit(0)` on all four** |
| wrong sentence planted | 4 `MIRROR MOVED` + stale entry | **4 + `LUPIN_MIRROR_LAG[0] … never fired`** |
| module with no fence planted | selftest red | **`every_mirror_lag_entry_has_blocks_to_fence` panics** |
| with the entry | 440 blocks GREEN | **`doc-examples: 440 block(s), GREEN`** |

## 2026-09-14 — std takes the release: the pin at 0.2.14, the range functions eleven changes late, and three windows rows that were asserting the wrong host (#38)

**The pin moves two releases.** wolf 0.2.12 (`a7f517e`) -> **0.2.14**
(`30731a6`), lupin 0.1.34 (`c9237c1`) -> **0.1.36** (`a7f517e`), whole
archive pair by digest (`80407e31…`, `41f21002…` — the digests lobo's
lobo#22 verified), never a source build (`773df4f`). The data pin follows
the compiler (+23 anchors, 0 removed; the clause snapshot re-vendored
beside the registry). lupin 0.1.36 conforms to v0.2.12, so the gap at
tags is TWO releases and on the compiler's side for the first time.

**Predicted, then measured** (scratch `sc48-stdtest-2.log`, 402 rows):

| prediction | predicted | measured | miss |
|---|---|---|---|
| lupin rows lit by wolf-interp#109's fs tier | 15 | **11** | 4 rows on 4 `fs_*` names outside 0.1.36's 22 (F-0128, wolf-interp#112) |
| compiler-lane rows moved by 0.2.13+0.2.14 | 2 | **4** | `str/end_relative_get` ×2 — F-0096's own predicted flip, missed by the reader (F-0096 CLOSED) |
| `wolf fmt --check std tests` at 0.2.12 / 0.2.14 | 0 / 0 | **0 / 0** | none — B3's "54" was `4f796b1`'s tree, since re-laid |
| `ops/dispatch_tier`, `div_zero_trap` on native | still `unsupported` (c06) | **still `unsupported`** | none; the string lost ", c06" |
| `mirror-lag(E0501)` row | stays | **stays** | none (wolf-interp#102 open) |
| wolf-lang#357's surfaces on lupin | alias/list literal refused | **refused at PARSE** (E0201); accessor **declined by name** at resolve | the phase is the whole cost story (F-0130) |
| std.range tests at 0.2.14 | exit(0) ×4, trap(overflow) ×1 on both rungs; lupin `mirror-lag(E0301)` | compilers **as predicted**; lupin **`unsupported`** by name | the rig's word, not the code |
| the three windows rows after the fix | `exit(0)` on `rig (windows-latest)` | **green** — absent from run 34910870288's red list, only their `unsupported(lupin/wolfc)` conservatism lines | none — and the step is STILL red there, on three json rows that overflow the checked machine's stack (F-0132, wolf-lang#382), red at trunk too and never counted |

`doc-examples` 436 blocks GREEN before and after; `ulp` 200 GREEN;
`lint-conventions` 5 rules; `fmt-lu` 458 fixed points at 0.2.14.

### wolf-std#30 — `std.range` is four functions (F-0030 CLOSED)

`[type.range]` (wolf-lang#357) makes `range[int]` a nameable type with
`start`/`end`, `end` exclusive always. Measured at the release binary:
`std/range/range.lu` was `fail(E0301)` on BOTH compiler rungs at 0.2.12
— the module did not compile — and runs on both at 0.2.14. One commit
per function: `contains` (`df1635f`), `len` (`109fd9e`), `clamp_to`
(`fe911ac`), `is_empty` on the accessor (`d2afb9f`, its ledger flip in `2ce7bce` — the first full gauntlet caught the flip missing on exactly that row); F-0030 closed
(`6df5c8d`), the issue closed by hand.

Two deviations from the issue's spellings, each measured: **`len` is the
count, not the signed difference** — `7..3` is a legal empty value whose
raw `end - start` is -4 at 0.2.14 — and it traps `overflow` when the
count does not fit an `int` (`len_overflow_trap.lu`, with `lo` annotated
`int` on purpose: a literal no context decides defaults to `i32`, E0415).
**`clamp_to` raises `none` on an empty range** (§2), a row the reviewed
signature lacked. The reference lane's cost is written where it is paid:
lupin 0.1.36 declines the accessor BY NAME, so all five `tests/range/`
rows are `unsupported` there, `is_empty` included (`run` ->
`unsupported`, deliberate), and the four examples are prose because
`doc-examples` has no mirror-lag word (F-0131, wolf-std#37).

**The alias is witnessed, not written into std.fs** (`80880ed`,
`tests/fs/alias_row.lu`, `run`/`run`/`mirror-lag(E0201)` — the ledger's
second mirror-lag row). One `error` line in a scratch copy of
`std/fs/fs.lu` darkened `fs/path_helpers.lu` at parse on lupin;
eighteen lupin rows import std.fs and fifteen were lit by this same
bump. F-0130; the trigger is wolf-std#36. The list-literal half has no
carrier.

### wolf-std#34 — the three windows rows stop asserting the POSIX word

`[os.proc.inherit]` says windows answers `unsupported` to a non-empty
inherit set and to `net_adopt_listener`, BY NAME. `net/adopt_rows`
(`9d850b9`), `process/start_with_inherit_rows` (`f41fbe4`) and
`process/prefork_handoff` (`8e4f5a8`) counted only the POSIX rows, so
on `rig (windows-latest)` each took its `unsupported` arm and exited 1
behind the advisory marker from #22 to #35 (run 34686645924). Each
call now records its arm, a file must take ONE posture, the printed
line is identical under both, and every other outcome has its own exit
code — an adoption where a refusal was owed, a mixed posture, a child
spawned on a host that says it cannot. No ledger word moves; native on
macOS reproduces every directive's hash, and **`rig (windows-latest)`
runs all three green at the head** (run 34910870288: absent from the
red list, `xtask: RED` for another reason). That reason is F-0132: the
step was red on SIX rows at trunk, not three — `json/number_posture_and_depth`,
`json/parse_misses` and `json/parse_shapes` overflow the checked
machine's stack on windows (`STATUS_STACK_OVERFLOW`, no record) at
0.2.12 and 0.2.14 alike, and #34's count grepped only directive
mismatches. Filed as wolf-lang#382; the marker stays until the checked
tier sizes its own stack.

### wolf-std#31 — a ruling, recommended and not landed

Option 3 (both `Ordering` impls as nested matches), re-measured at
0.2.14: the two witnesses are still refused by the same c06 construct
at the same span, so #35's 40-row recovery is unchanged by the bump
and nothing upstream is moving it. Priced on the issue as its own lane.

### Filed

F-0128 wolf-interp#112 (four `fs_*` names outside 0.1.36's tier),
F-0132 wolf-lang#382 (the windows stack overflows behind the marker),
F-0129 wolf-lang#381 (the checked machine's `capacity overflow` panic on
a wide range value — a crash, not a verdict), F-0130 wolf-std#36 (the
alias's trigger), F-0131 wolf-std#37 (doc-examples' missing word).
F-0096 CLOSED (wolf-lang#164) with the `end_relative_get` flip.

## 2026-09-12 — the residue: a step that ran and gated nothing, and two fences that were never wrong (#35)

**No pin moves.** wolf 0.2.12 (`a7f517e`) and lupin 0.1.34 (`c9237c1`)
are #33's and are unchanged. Nothing in `std/` gains or loses a public
function. This change is three rows #33 filed against itself plus the
CI defect it found, and the defect turned out to be the interesting one.

### `std-test` ran on three hosts and gated one (wolf-std#34, F-0127)

`ci.yml` marked the differential `continue-on-error` off macOS, so the
**job reported `success` while the step was RED** — and it had been RED
on `rig (windows-latest)` since wolf-std#18 lit the native rung at #22.
wolf-std#20 states a windows green twice on that reading and is wrong
both times.

F-0126 closed the second occurrence with a rule: read the STEP's own
output, never the job's conclusion. **Measured here, that rule is still
not sufficient.** Run 34672768728, asking the API for the step object
rather than the job:

```
{"name":"std-test (the differential; three lanes, three hosts)",
 "conclusion":"success","number":11,"status":"completed"}
```

while the same step's log ends `xtask: RED` and `##[error]Process
completed with exit code 1`. GitHub rewrites the conclusion at BOTH
levels; there is no level of the conclusion tree that carries the fact,
which is why three careful readings in a row got it wrong. What survives
is `steps.<id>.outcome`, the log text, and the `continue-on-error:` key
itself — the only one that exists before the run.

Three things land:

* **ubuntu's `std-test` is REQUIRED.** The marker narrows from
  `${{ runner.os != 'macOS' }}` to `${{ runner.os == 'Windows' }}`, on
  four consecutive `std-test: GREEN` readings of `rig (ubuntu-latest)` —
  runs 34602166418, 34618995826, 34668184512, 34672768728. #28's reason
  for the advisory marker was "the first completion at the new budget";
  it has completed four times.
* **The advisory host says its red out loud.** A verdict step prints
  `outcome` beside `conclusion` on every host and raises a `::warning::`
  when they disagree.
* **A `continue-on-error` step is no longer counted as coverage.**
  `workflow.rs` already refused to count `nightly.yml` for exactly this
  reason and had never applied the rule to a STEP inside `ci.yml`; that
  is the hole `std-test` sat in for four changes, satisfying
  `every_ci_step_runs_in_the_ci_workflow` the whole time. F-0113 asked
  *does this step RUN?* Nothing asked *does its red reach the merge?*
  `workflow::ADVISORY_STEPS` is now a blessed list carrying the command,
  the expression verbatim and the issue that retires it, gated by
  `selftest` in both directions in the already-required `rig` job.

**Proved RED on three planted failures before landing**, each exit 101:
the marker widened back to `!= 'macOS'` (unblessed expression), a marker
added to `fmt-lu` (unblessed step), the marker deleted with the blessing
left standing (stale blessing). And proved in CI on a throwaway branch
carrying one planted red row on every lane.

### #28's last two prose examples go back into their fences (wolf-std#32)

Both were prose for a filed compiler bug, both bugs closed in v0.2.12,
and neither claim was ever wrong — they were green fences a pin bump
broke. `cmp.total_cmp`'s four `==` lines return **verbatim** as #28
promised (wolf-lang#336), and `json.as_float`'s `from_int` line rejoins
the fence it was cut from (wolf-lang#337).

**Predicted 436 blocks before the run and measured 436**, against
wolf-std#32's own guess of 437: the extractor counts BLOCKS, cmp's four
lines are one new block, and json's line rejoins a block already
counted. Lane by lane over the tree, before -> after:

```
lupin  exit(0) 404 -> 405      wolfc  exit(0) 434 -> 435
native exit(0) 370 -> 370      native unsupported 65 -> 66
```

Two lanes of three. The new cmp block is `unsupported` on the native
rung, for wolf-std#31's reason exactly — which is the next entry.

### std.cmp's native-rung cost is std's own, and it is removable (wolf-std#31)

#33 recorded, as a cost of shipping `trait Num`, that every importer of
std.cmp loses the native rung to `impl Eq for Ordering`'s product
pattern, and asked which of three shapes to take. #35 took the
measurement the issue said would decide it.

**Option 3 is writable at these pins.** With both `Ordering` impls —
`Eq` *and* `Ord`, which the issue did not name — rewritten as nested
matches, arm for arm identical, a probe importing std.cmp goes
`unsupported` (`phase_reached: mem`) -> `exit(0)` (`phase_reached: run`)
on the native rung.

So the ruling is split, and it is not the one #33 defaulted to. The
compiler's refusal is **by design and not a lowering gap worth filing
upstream** — `deep trees, c06` is a named, tracked conservatism
answering honestly. But the **cost is std's own, not the import's**: it
buys nothing, and every importer is paying for a `match (self, other)`
that had no reason to be a product pattern.

**And it is 40 rows, not the ~13 the issue estimated.** The full
402-row three-lane differential with the rewrite applied moves exactly
40 rows from `unsupported` to `run` on the NATIVE column and **nothing
else moves** — no row shallower, no directive mismatch, no regression:

```
testing 10   map 6   cmp 6   sort 5   search 5   x/* 4   ops 3   rand 1
conservatism ledger  190 -> 150 entries
```

`impl Ord for bool` keeps its product pattern deliberately: its arms are
bool LITERALS, and the refusal is specifically an enum or row TEST
inside a product pattern.

**Not landed here.** Forty ledger rows are a lane's work, verified by a
second full differential, and they should not arrive in the same PR as
the CI gate. The measurement, the rewrite and the row list are on
wolf-std#31; the clause note is at `impl Eq for Ordering` so the next
reader meets it at the code rather than in an issue.

### wolf-std#30 — not taken, and the reason changed under the lane

`range[int]` as a nameable type needs **wolf v0.2.13**, which was
untagged when this lane opened (`404` on the ref) and was **published at
07:49 the same morning**, inside the window. Left open deliberately: the
contract's instruction was conditional on the tag existing beforehand,
and taking it means a pin bump plus F-0030's three functions plus a
differential against a compiler this repository has never observed. The
tag's arrival is reported rather than acted on.

## 2026-09-12 — the alias lands: `trait Num`, the word the ledger did not have, and a mirror that parses the form without expanding the bound (#33)

Pins move to **`wolf 0.2.12`** (`a7f517e`) and **`lupin 0.1.34`**
(conformance pin `c9237c1` — the v0.2.11 tag), both from the release
archives BY DIGEST, never a source build, the whole archive pair, and
`--version`-verified at every use. The gap narrows for the first time in
four bumps and both halves sit on TAGS: seventeen commits, two changes
(wolf-lang#338, wolf-lang#350), the compiler ahead. #28's was 91 commits and six changes.

Registry `c9237c1 -> a7f517e` predicted **471 -> 475, +4, dropped 0,
moved 0**, with the four keys named in advance — `gram.fmt.break`,
`gram.fmt.paren`, `mem.region.edge.elem`, `type.float.rem`. Measured,
key sets diffed both ways: exactly that. The prediction held because
#22's rule was followed and the KEYS were counted rather than the
subjects: the three clause names the bump's own summary leads with
(`gram.inv.ctx`, `gram.item.let`, `type.interp.union`) are all already
registered and publish nothing. The conformance clause is
byte-identical, so `REGISTERED_NS` does not move. Corpus 578 -> 580.

### `trait Num` ships, and so does `impl Rem for f64` (wolf-std#26)

The two items #28 withheld, on the triggers #28 itself wrote down, and
both triggers were MEASURED before a line was written rather than read
off a release note.

`[type.trait.op.alias]`'s form needed "the wolf-interp release whose
conformance pin is at or past wolf-lang `c9237c1`". lupin 0.1.34 pins
exactly `c9237c1` and parses the alias (wolf-interp#92), so
`pub trait Num = Add + Sub + Mul + Div + Rem + cmp.Eq + cmp.Ord` goes in
verbatim from the clause. `Eq` and `Ord` stay std.cmp's and are
qualified, because wolf binds whole modules and has no item imports: the
bound a caller writes is `[T: ops.Num]` and there is no other spelling.

`impl Rem for f64` needed wolf-lang#327, and #327 went the LOWERING way
— wolf-lang#350's `[type.float.rem]`: `fmod`, truncated remainder, sign of the
dividend, `x % 0.0` NaN, nothing traps, `Opcode::Frem` on both backends.
`7.5 % 2.0` is `1.5` on lupin, on the checked tier and on the native
rung, measured one lane at a time. So `Num` is satisfiable at `f64` on
the day it lands rather than a release later.

**The cost, stated as a cost.** The alias needs `use std.cmp`, and every
importer of std.cmp pays the native rung `unsupported — an enum or row
test inside a product pattern (deep trees, c06)`. So
`tests/ops/dispatch_tier.lu` and `tests/ops/div_zero_trap.lu` drop `run`
-> `unsupported` on native. An honest refusal on one rung, the same one
every `cmp/*` and `map/*` row already carries, and the price of shipping
the clause's surface rather than a subset of it.

### `mirror-lag(E…)` — the word the ledger did not have (wolf-std#27, F-0121 CLOSED)

`tests/ledger.toml`'s lupin column was
`run | unsupported | slow | divergent(…)` and `ledger.rs` refused
`fail(…)` there BY NAME, so a test whose lupin verdict is `fail(E…)` had
no legal spelling at all and was a red no ledger edit could green.
`divergent(…)` was built at `6550ed6` for the OPPOSITE direction and its
vocabulary describes what lupin DOES, never what it refuses.

The word is lupin-only and carries the CODE on purpose: the row says
which grammar the mirror is short of, so it reds when the code CHANGES
and not only when the lag ends. The runner invokes the lane, demands
exactly `fail(<code>)`, prints a mirror-lag ledger naming every such row,
and reds on anything else — a HEAL included — so it retires ITSELF at the
mirror release. Depth is FAIL-depth, not run-depth, so the day a
mirror-lag row starts running the red reads "deeper than the ledger
claims". Selftests both directions, which is rule 2 of the issue.
`fail(…)` is still not a lupin word, deliberately.

### And the word found a carrier the change set out expecting not to need (F-0123, wolf-interp#102)

wolf-interp#101 mirrors wolf-lang#328, so the alias form parses under lupin 0.1.34. It
parses, and a bound written against it RUNS — when the alias is declared
in the ENTRY FILE. Reached through an import it expands no bound at all:

    fn twice[T: tiny.Num](a: T) -> T { a + a }   lupin  fail(E0501)
    fn twice[T: tiny.Add](a: T) -> T { a + a }   lupin  exit(0), "42"

Same import, same file, same program, one token apart; both compiler
rungs run both, at `int` and at `f64`. Two files, twenty lines, filed as
wolf-interp#102. wolf has no item imports, so `ops.Num` is the only
spelling any caller has — an alias that works only when the caller
re-declares it locally is an alias no library can publish, and
`[type.trait.op.alias]`'s own worked example is std.ops + std.cmp.

`tests/ops/num_alias_tier.lu` is the ledger's first `mirror-lag(E0501)`
row, with `tests/ops/dispatch_tier.lu` beside it as the control.

### The fmt pass: thirty-five files, not the thirty-three predicted (F-0124)

wolf-lang#339's closing comment and the v0.2.12 CHANGELOG both say
"wolf-std `7582e7a` 33 files", measured against trunk `be348b9` plus the
fix branch. Measured here with the RELEASE binary over the same tree:
**35**, by the directory walk and by the explicit 452-path file list,
the two sets equal. Twenty carry #339's orphaned receiver-dot removal,
four carry #303's braced-if chain, the rest are argument-list,
type-application and error-set re-lays. Neither formatter commit in the
span accounts for the extra two — #340 moves no file here, verified at
all five `else (` sites. Re-laid in three commits, one per directory,
committed as the tool lays them.

**Zero behaviour motion.** Thirty-two of the thirty-five have ledger
rows this change never touched and every one reproduces its recorded
word; the other three were measured at their new words BEFORE the re-lay.
402 rows, 435 doc blocks, 200 ULP references, all three lanes exact.
`fmt-lu` is green over all 453 committed `.lu` files and `wolf fmt` is
idempotent over the tree in one pass; the exception class
(`//! fmt: relaid`) stays empty for the second change running.

### Twelve doc examples come back, and six of them had never existed

F-0118 itemized the cost of the imported-trait refusals in std's own
headers. wolf-interp#101 closed both (wolf-interp#96 and #97), so std.map's five
`[K: Eq]` examples and std.cmp's `Eq for f64` caveat return to fences,
and std.ops gets six — the first fenced examples that module has ever
carried. 423 -> 435 blocks, GREEN.

### Fifteen rows moved, measured before the ledger was touched

The gauntlet ran at the new pins over the UNTOUCHED ledger (`42a0a4a`'s order
rule) and was red on exactly fifteen rows: two on wolf-lang#336, two on
#327, two on #337, nine on wolf-interp#96. The first clean reading of
`tests/cmp/total_cmp_relational.lu` — a file no compiler had ever been
able to type — answered W0402 on `0.0 - inf`, in the one file in this
repository whose subject is signed-zero ordering. F-0125: a file nobody
could type is a file nobody linted.

### wolf-std#20 closes, and the reason two lanes thought it already had is F-0126

**The windows rig has been RED on three native rows since #22 and the
job says `success`.** `ci.yml` marks `std-test` `continue-on-error` off
macOS, so an advisory step's RED never reaches the job's conclusion — and
`std-test`'s summary line ("0 divergent / 0 unstable / 0 slow") counts
ledger WORDS and prints identically on a red run. #28 and t02 both read
the job and both recorded windows GREEN; run 34602166418's step carried
FIVE reds, two of them `net/reuse_port` at exactly the `c11ba3ce…` hash
wolf-std#20 opened with, and the #29 head carries the identical five.
`7223653` recorded this class once already; its rule was about a pipe,
and the sentence that was missing is that **a lane which is
`continue-on-error` has no exit code to read, so it is read from the
STEP's output and never from the job's conclusion.** At #33's head the
windows list is three (`net/adopt_rows`, `process/prefork_handoff`,
`process/start_with_inherit_rows`, all native, all `exit(1)` for an
`exit(0)`, all handle-inheritance-across-a-spawn) — filed as wolf-std#34
with the observation that ubuntu can go REQUIRED today. F-0126.

### wolf-std#20: the directive can say "either" now

`net/reuse_port`'s header claimed its stdout was "the same on every host
BY CONSTRUCTION" and printed `served: {served}` as its first field, so a
host that refused `SO_REUSEPORT` BY NAME — the lawful answer
`[os.net.listen.opts]` describes — printed `served: false` and failed a
byte-exact directive that says `true`. That is the `c11ba3ce…` hash the
windows runner reported three times at #17. `served` is a GATE now, not
an assertion: the four relations are measured on a serving host and
vacuous on a refusing one and the stdout is identical either way. The
witness asserts the capability's relations, not the host's posture — the
decision the issue routed here, and it does not depend on two lucky
runners. **Measured on the windows runner**: the row is `staged, 3
lane(s) observed` with no red at run 34668214219, where it was two reds
at the two previous heads. That is the first time it has actually come
off the list, and it came off at a mechanism rather than at a runner.

## 2026-09-11 — the fixed points: the `wolf fmt` rule gets a mechanism, and the 32 files it had never been enforced on (#29)

No pin change. `wolf 0.2.11` (`c9237c1`) and `lupin 0.1.33`
(conformance pin `662b14c`), both taken from the release archives by
digest, both `--version`-verified at every use.

**`cargo xtask fmt-lu` is the twelfth step of the gauntlet and a step of
the workflow's `gates` job.** `wolf fmt --check` over the 452 committed
`.lu` files under `std/` and `tests/`, batched at 64 paths per
invocation for the windows command-line cap, red on drift, with
`selftest::every_ci_step_runs_in_the_ci_workflow` holding both ends of
the pair. `cargo fmt --all --check` has gated the RUST since `e39f8cf`;
nothing anywhere gated the WOLF, so the `wolf fmt` rule — "`wolf fmt` is law for every
committed `.lu` here" — had been asserted in commit messages for a dozen
changes and enforced by nobody (F-0117, wolf-std#21). It landed BEFORE
the re-lay, so one commit in this history has the gate present and
naming the 32 files it refuses.

**Thirty-two files re-laid, at a third pin that says the same thing.**
#22 measured the 32 at `wolf 0.2.10` and checked the set was identical
at `0.2.9`; #29 re-measured at `0.2.11` before touching anything and
got the same 32 in the same order, the sorted lists equal line for line
a third time. Standing drift at every pin this repository has carried a
formatter through, not a bump artefact.

**Zero behaviour motion, predicted in writing and measured both ways.**
`std-test` and `doc-examples` were run over the pre-re-lay tree and
again over the re-laid one and the two logs diffed rather than read as
two GREENs: the **401 std-test rows are byte-identical** under `cmp` with
no normalization, the summary line is identical (401 tests, 763 forward
tags, 202 conservatism entries, 0 unstable, 0 slow, 0 divergent), the
1,269 doc-example lane observations are byte-identical modulo line
numbers, and the verdict census is 1183 `exit(0)` + 86 `unsupported` on
both sides. The only textual difference in 1,695 observation lines is
the doc-example line numbers in the four std files whose length changed.
The formatter drops two parentheses that could have been load-bearing —
the constant-time compare in `std/x/tls/handshake` and `(expr?).len` in
`tests/net/unix/stream_surface.lu` — so both were probed directly rather
than argued before the gauntlet ran.

**The classes partition the 32:** six are blank-line and brace canon
alone, fourteen are width alone (a long argument broken out, or a
continuation joined back because it fits), and twelve carry a layout
that is the FORMATTER's defect — seventeen calls broken after the
receiver's dot with their arguments at the method name's own column,
eight generic type applications split, three error sets split, and four
lines left past 100 columns that `wolf fmt --check` then accepts. Those
twelve are committed as the tool lays them and are not hand-fixed: a
file the formatter cannot make a good fixed point of is a wolf-lang
filing. Filed as wolf-lang#339, with the over-width half added to
wolf-lang#303 as four witnesses in three positions that are not `if`
chains.

**Neither of the two formatter defects wolf-lang#338 is fixing has a carrier
here, and that was measured rather than assumed.** wolf-lang#314's shape
(a closure body starting with `(`, printed `fn(c)(…)`) occurs zero times
in 452 files; wolf-lang#303's shape (an `if`/`else if`/`else` chain past
the width) has 53 candidate lines and not one over 100 columns. So the
answer to "which of the 32 retire when wolf-lang#338 lands" is **none**.

**The exception class is empty.** wolf-lang's corpus gate carries
`//! fmt: relaid` (`[gram.fmt.canon]`'s one declared exception); no file
here needs it. Every one of the 32 becomes a fixed point, `wolf fmt`
over the tree is idempotent in one pass, and `fmt_lu.rs` ships with no
path list at all.

**wolf-std#11 closed**, all twenty-nine items verified landed against
the tree rather than off the log — including item 25, whose honest
resolution is a count-method note saying the original rule cannot be
recovered, and whose follow-through (every census row since states its
rule in the row) has happened.

## 2026-09-11 — the std takes the eleventh, and a module nobody could type turns out never to have been read (#28)

`wolf 0.2.10` -> `0.2.11` (`c9237c1`), `lupin 0.1.31` -> `0.1.33`
(`18de030`, conformance pin `662b14c`). lupin takes TWO releases in one
chase for the second time in this ledger's life, and the pairing gap
opens to **91 commits** with the compiler ahead — six changes, wolf-lang#306
through wolf-lang#328, the widest it has ever been. The mirror's pin is exactly
the tag this repository's own data pin carried through #22.

Six deltas across the span classified in `tools.toml` before anything was
measured, with the two that ARE the change named first: wolf-lang#324's key
protocol and wolf-lang#328's operator bridge. Registry `662b14c` -> `c9237c1`
predicted 458 -> 470, +12; measured **458 -> 471, +13**, dropped 0,
owners moved 0, key sets diffed both ways.

**The prediction missed by one and it missed three ways, which is more
useful than missing by none.** #22's rule — a spec commit's subject
names the CLAUSE, not the anchors — caught all three.
`[abi.native.closure]` was predicted new and was already registered (its
commit says "rewritten", and a rewritten clause publishes no key);
`exec.checked` arrived beside `exec.checked.budget`, two keys for one
clause name; and `os.fs.open` belongs to an wolf-lang#306 that no summary of this
bump mentioned. **And `exec` is a thirteenth namespace** —
`every_published_anchor_sits_in_a_registered_namespace` went RED naming
`exec` and 2 before a human read an issue, for the third time, and the
snapshot, the clause and `REGISTERED_NS` moved in one commit per
`[conf.anchor.ns.admit]`.

**`std.ops` is new, and it is what F-0004 has been filed against since
`39b2b37`.** Six operator traits (`Add`, `Sub`, `Mul`, `Div`, `Rem`, `Neg`)
with their primitive impls, transcribed from `[type.trait.op]` because
E0514 refuses any other shape. Every body is one operator expression: the
clause says the primitive impls ARE the builtin operations, so
`[T: Add]` at `int` is the machine add and nothing is interposed. It is
the one trait module in this tree whose native lane is lit, because it
imports nothing.

**Two items of that surface are withheld, both on measurements taken
before anything was written.** `impl Rem for f64` is not shipped: its
body is `self % other` by the clause and both compiler tiers refuse it,
and with the impl present and NOTHING CALLING IT a program that imports
the module and adds two ints drops from `exit(0)` to `unsupported` on the
native lane (wolf-lang#327, with a correction to that issue's own text —
at v0.2.11 the checked tier refuses `%` on floats too, so the
disagreement is compiler-versus-interpreter). And `trait Num` is not
shipped anywhere: the alias form is `E0201` at PARSE under lupin 0.1.33,
which is the FILE and not a row, and the nursery cannot hold it either
because a lupin `fail(…)` has no legal ledger word (F-0121,
wolf-std#27).

**`std.cmp` retires two sentences it has carried since `39b2b37`.**
`impl Ord for str` ships and F-0006 retires — the finding said one
rejected body would poison every importer and it does not, re-measured on
three lanes. And `impl Eq for f64` REVERSES the `39b2b37` decision: since the
operator bridge landed, `==` on a type parameter IS `Eq.eq`, so "IEEE
comparison stays on the builtin operators" and "goes through `Eq`"
stopped being two different places, and withholding the impl would only
have made `f64` the one primitive whose `==` does not work under a bound
while `<` under the same bound did. The law caveat is on the impl:
reflexivity fails at NaN, exactly as the builtin does, and the one place
a total answer is owed is `Ord`. `impl Eq for char` and `impl Ord for
char` land with them, the first because `[type.map.key]` names four keys
and this module shipped three impls.

**`std.map` stops being a filing and becomes a module — and the first
reading found a bug in it.** F-0011's three questions become two rulings
and one unchanged sentence: the key protocol is `str`/`int`/`char`/`bool`
with no `Hash` half, `tally` is std's the way the filing recommended, and
iteration order is still unspecified. Six ledger rows move to a `run`
wolfc column. But `set`'s body — `m[k] = v`, written at `3762a3c` and never
read by a compiler, because `Map` was not a type — is `E1004` at the pin
that types it, and the refusal took the WHOLE module down on both rungs.
It is `m[k] = copy v` now. **F-0119** is the general shape: an
`unsupported` row for a STRUCTURAL reason is not a lane that passed, it
is a lane that never looked, and the day the reason goes away a change
should budget for a body being read rather than for a row flipping.

**THE GAUNTLET WENT RED ON ITS FIRST RUN AT THE NEW PINS, ON SIXTEEN
ROWS, AND THE RED IS THE PROOF.** A ledger edited before a measurement
would have gone green and proved nothing (`42a0a4a`'s lesson, followed). Six
of the sixteen were predicted in `tools.toml`; ten were not, and they are
where the change's two new findings came from. Every one was re-run alone
before its word changed. Fifteen ledger rows move — the largest
single-change motion this repository has recorded — and **five TEST
bodies are rewritten by the bump**, a census row that has never existed
before.

**`==` on a std type cannot dispatch from any file that imports it, and
that is the one thing this bump made worse.** `[type.trait.op]` resolves
the operator trait by BARE name; `use std.cmp` binds `cmp`; wolf has no
item imports. So `less == greater` on two `Ordering`s is `E0301` on both
compiler rungs, with a fix-it neither half of which can be followed —
nothing brings `Eq` into scope, and the `impl Eq for Ordering` it asks
for already exists in std.cmp. Inside `std/cmp/*.lu` the name is bare and
`==` works; one `use` away it does not, for every user type any library
will ever publish, in the release whose headline is operators on user
types. Two entry tests green since `39b2b37` are `fail(E0301)` on two lanes
each and are ledgered as its regression witnesses, NOT rewritten around
it. wolf-lang#336.

**And the checked tier answers a float comparison wrongly, which an
`unsupported` had been hiding.** `let n: int = 4; let a = n as f64;
a == 4.0` is `false` on `--checked` and `true` on `--native` and lupin;
the value prints as `4` on all three and compares equal to itself. Not a
magnitude story, not a regression — v0.2.10 gives the identical `false`.
It surfaced because `json/number_posture_and_depth`'s wolfc row was
`unsupported` for `methods on generic std data`, wolf-lang#324 removed that
refusal, and the program ran on that tier for the first time in its life
and returned 4. **F-0119 twice in one day, in two modules**, and the
second time the dark lane was hiding a wrong ANSWER rather than an unread
body. wolf-lang#337; both assertions go through `stringify` until it
closes.

**Two fenced doc examples went to prose, and neither was wrong.**
`std.cmp.total_cmp`'s four lines have run on every lane since `39b2b37` and
are `fail(E0301)` now (#336); `std.json.as_float`'s `from_int` line has
run since `77bb253` and is `exit(2)` on the checked tier (#337). §4 says a
fenced block must RUN and that a static rejection is as much a doc bug as
a wrong answer, so both are prose with their issue named and both come
back when it closes — 424 blocks would have been the count, 423 is the
measurement. 

**Half of F-0002 is now false, and the surviving half is about the
import.** `cmp.Eq.eq(a, b)` through a `use` is `unsupported` on lupin
while the byte-identical trait declared in the ENTRY FILE runs on all
three machines — twelve lines, two files, filed as wolf-interp#96. So
wolf-std#24's prediction that std.map's `[K: Eq]` five could become
fenced examples is wrong: they run on the checked tier and not on the
reference machine, and doc-truth wants the reference machine. A witness
that declares its trait locally cannot say anything about a trait reached
through `use`, and this repository's std is the only corpus in the org
where every trait is imported by construction.

**wolf-std#23 answered, and half of it turned out to be unspellable.**
Four returning twins ship (`sorted_by`, `sorted_ints`, `sorted_floats`,
`sorted_strs`), each its in-place twin over a copy. The prefix does not,
and not as a decision: `fn take` is `E0008: `take` is a reserved
keyword` on BOTH machines, so there is no spelling of that function —
and `xs[..n]` runs on all three lanes at these pins, so §8 forbids a std
name shadowing it anyway. The chain is `sort.sorted_ints(xs)[..2]`, it
runs, and the book can stop fencing it as text. **F-0120**: before
designing around a name, check that the name can exist.

**wolf-std#19 and the timing half of #20 close, and nothing was relaxed
to close them.** #22 said the ubuntu kill and the windows timeouts were
one bug seen through two ceilings and filed F-0116 saying the cost was
the CHECKED tier's memory. wolf-lang#308 is the fix and v0.2.11 carries
it; the clause's own prose names this repository's row at 16.6 GiB.
Re-measured cold: `cavp_sha256_long` 30.2 MiB, `cavp_sha384_long`
40.4 MiB, `cavp_sha512_long` 40.0 MiB, under two seconds each, each an
honest `unsupported — step budget exhausted`. Predicted 45–55 MiB and it
came in under the band. `std-test` runs on all three hosts again, the
60 s per-row ceiling stands unchanged and no longer binds, and
`STD_TEST_TIMEOUT_SECS` is still not set — #22's answer to #20's
either/or was NEITHER and it is still neither.

**wolf-std#25 answered in `std.list`'s header.** `insert`, `remove` and
`truncate` are all here with bodies, fenced examples and three-lane rows;
what does not work is the METHOD spelling on the builtin `List`, which
std cannot extend. The gap was in what a learner is told.

## 2026-09-11 — the std takes the tenth, and the runner that dies is not dying of what we said (#22)

`wolf 0.2.9` -> `0.2.10` (`662b14c`), `lupin 0.1.30` -> `0.1.31`
(`e9c55b4`, conformance pin `4c60946`). The pairing gap reopens at
**51 commits** with the compiler ahead — one whole release, wolf-lang#288 plus
wolf-lang#294 and wolf-lang#295 plus wolf-lang#296 — which is the widest it has been since `42a0a4a` and the
ordinary posture rather than `b0df3f3`'s inversion. lupin 0.1.31 lands ON a
wolf-lang tag for the first time since #12, and `wolf 0.2.10`'s pairing
line names exactly the interpreter this box carries, which after five
stale bumps is worth a sentence.

Eight deltas across the fifty-one-commit span were classified in
`tools.toml` before anything was measured, with the one to watch named
(wolf-lang#296's `[type.fn.ret]` and `[type.row.operand]` — this repository is 596
`pub fn` whose bodies end in a tail) and the two that cannot reach this
tree argued rather than assumed (wolf-lang#294 and wolf-lang#295's range patterns, which no arm here
writes; wolf-lang#296's E0416, because all twenty indexed assignments in the tree
are a `Map` or a `List`). Registry `4c60946` -> `662b14c` predicted
448 -> ~455, +7; measured **448 -> 458, +10**, dropped 0, owners moved 0,
key sets diffed both ways, `[conf.anchor.ns]` byte-identical.

**The prediction missed by three and all of it is one clause.** #17's
counting rule — a new leaf under a new parent costs two — was carried
forward to `type.fn` and `type.row` and was exactly right, four predicted
and four measured, both parents read out of the OLD registry. `[type.unit]`
was counted at one key and registers **four**: the family head plus
`consume`, `context` and `discard`, three sub-anchors its spec commit's
subject never mentions. The rule one indirection further out: **a spec
commit's SUBJECT names the clause, not the anchors.** And the same class
of sentence, wrong the other way, in the same span — wolf-lang#294 and wolf-lang#295's spec commit
says "anchors 453 -> 454" where the file reads 452 -> 453. Filed as
wolf-lang#309.

**Zero ledger motion, and this time zero was the prediction.** 397 rows,
three lanes, 0 divergent, 0 unstable, 0 slow skips. wolf-lang#296's two clauses
could not move anything because the mirror had already landed them: lupin
0.1.31's #73 and #81 are what wolf-lang#284 cites as its own witnesses,
so both machines tightened, in that order.

**W0601, predicted at zero and measured at zero.** wolf-lang#288 makes a `!()`
tail in a unit context a warned discard. All 29 of std's `-> () ! {...}`
functions end in `?`, every statement-position call in `tests/` is
infallible, neither corpus writes a closure literal — scanned before the
run, and the run agrees over 397 rows and 421 examples on a rig that
denies warnings.

**`str + char` is taken, one change after it was measured and declined.**
`std.strbuf.push` had a body of `b.s = "{b.s}{c}"`: a string built
through an interpolation hole for one reason, that `+` refused a `char`,
sitting one function below `push_str`, whose body is the `b.s += s` it
becomes. #17 declined it in writing for a reason that was a release date
— wolf-interp#78 unmirrored at lupin 0.1.30, and a refusal in a std SOURCE
file takes a module dark on that lane rather than costing one row. wolf-interp#82
mirrored it; 0.1.31's own release line is "concat_mix_char closes". Zero
ledger motion came with the change, which is what "a release date and not
a semantics" meant. `push_str`'s doc loses a sentence that had been false
since `[type.str.concat]` along the way.

### The windows native lane, lit (wolf-std#18)

`bins::native_rt()` resolved `$WOLF_RT_LIB`, else `libwolf_rt.a` beside
the driver. The windows archive ships the native rung's runtime beside
`wolf.exe` as `wolf_rt.lib` — rustc's own spelling for an MSVC target,
and the same name `wolf_driver`'s own `RT_LIB_NAME` stages and links — so
that host printed `SKIP: no libwolf_rt.a` at a file sitting in the
directory it had just looked in. **A lit lane reported as dark, which is
F-0114 wearing the other hat.** The name is `cfg!(windows)`-selected now,
and `native_rt_absence()` tells ABSENT from PRESENT-UNDER-ANOTHER-NAME so
the four SKIP sites cannot say the wrong one again.

windows runs three lanes in `rig` and three in `gates` as of this commit.
`doc-examples` and `ulp` are advisory THERE for this landing, on exactly
the steps whose behaviour changes from dark to lit and on no other host;
timeouts 75 -> 120 and 20 -> 60. The linker question #17 left untested
is answered off the driver's own discovery order before the run —
`find-msvc-tools` for `LIB`, then `lld-link`, the VS-bundled `lld-link`,
rustup's `rust-lld`, MSVC `link.exe` — and the prediction, with the other
three, is in the findings register, in the history at `d651cf92`, where the run can be read against it.

### The ubuntu runner is not dying of what wolf-std#19 said (F-0116)

wolf-std#19 read the exit 143 as the cost of "one native compile-and-link
of the largest generated file in the tree". Measured, one row and one
lane at a time:

| lane | verdict | wall | peak RSS |
|---|---|---|---|
| `wolf conform-run --checked` | `unsupported` (`step budget exhausted`) | 6.7 s | **16.6 GiB** |
| `wolf conform-run --native` | `exit(0)` | 0.42 s | 57 MiB |
| `lupin conform-run` | `unsupported` | 16.7 s | 606 MiB |

The native lane is the cheapest of the three by two orders of magnitude.
A ledger word is what the rig EXPECTS and never permission to skip a
lane, so `wolfc = "unsupported"` means the checked tier runs and is
observed declining — and it reaches **16.6 GiB** on a host with 16 GB
before its **step** budget fires. Nothing bounds the allocation.

Reduced to twelve lines with no std and filed as **wolf-lang#308**:
`s.bytes()` on the checked tier materializes a view per call against a
shrinking `str` and never reclaims it, so a walk is quadratic in memory —
15.4 MiB at n=512 to 1868 MiB at n=8192, ×3.8 per doubling, against 54
MiB flat on the native lane and 12 MiB on lupin. Swap the `.bytes()` for
a `.len` read and keep the slicing and the curve flattens.
`std.hex.decode` walks exactly that shape and the CAVP rows hand it
25,600 characters. v0.2.10 does not change it; v0.2.9 measures the same.

**wolf-std#20's open question resolves to neither of its two answers, and
both halves are measurements.** `slow` is not available — it is
lupin-only by the ledger's own grammar and these are the `wolfc` column.
A bigger ceiling is the wrong direction — the 60 s timeout is the only
thing standing between the windows job and wolf-std#19's exit 143, since
the ubuntu kill and the windows timeouts are one bug through two
ceilings. The ceiling stays and the workflow says why. What DID move on
#20: a stdout mismatch now prints the observed TEXT beside the hash, from
the `stdout_inline` the record protocol has carried all along, so the two
deterministic windows divergences are readable off the next run's log
instead of needing a windows box.

### What the first lit windows run said

Both windows jobs print `doctor: native rung — wolf_rt.lib at … (lane
lit)`, and the lane **links**: 370 doc-example blocks ran on the native
rung there, every one `exit(0)`, and `ulp: native reproduces all 200
recorded values exactly` on that host for the first time. The linker
question #17 declined to guess at is answered by the ordinary output of
an ordinary step. `gates`' two steps are required again after two greens
read line by line; `rig`'s `std-test` stays advisory there.

**The budget was wrong by an order of magnitude, in the cheap
direction**: `gates (windows)` budgeted 60 min, measured **3**; `rig
(windows)` budgeted 120, measured **48**, up from 46:46 on two lanes. The
arithmetic assumed the native rung compiles most of what it is handed. It
declines most of it by name — 206 conservatism-ledger entries on that
host — so the third lane costs about ninety seconds. **A lane's cost is
the rows it ACCEPTS, not the rows it is offered**, and the ledger says
which is which before any run. Timeouts to the measurement: 90 and 20.

**Neither of wolf-std#20's two deterministic rows is a divergence**, and
the `stdout_inline` change is what showed it, on the first run it
shipped in. `fs/fstat_rows` differs by **one blank line**, printed by the
test's own `fs.close(…) else |_| print("")` arm — which fires only on
windows, because that is the host where opening a directory answers
`denied`, which is the row the test is about. The arm is `else |_| {}`
now and moves no byte on any other host. `net/reuse_port` differs in one
of five facts, `served: false`, which the program sets itself when
`reuse_port` answers `unsupported` — true on a platform with no
`SO_REUSEPORT`. Its directive cannot say "either"; that one is left to a
`std.net` change. Three native-column rows fail on windows that no host
had ever observed, all descriptor-handoff — first observations, not
regressions.

**F-0116 reached `macos-latest`.** The `push` run of `ec5087e` went RED
on `cavp_sha512_long.lu [wolfc]: timed out after 60s` where the
`pull_request` run of the same commit was green half an hour later. The
timing family is not a windows problem: it is those three rows on every
host, and the one lane this repository requires is one unlucky
scheduling away from it until wolf-lang#308 lands.

### F-0117 — the `wolf fmt` rule is law in the commit messages and gated nowhere

`wolf fmt --check std tests` names **32 files** that are not canonically
formatted — six under `std/`, twenty-six under `tests/`, all of them
width cases. The identical set at the v0.2.9 binary, so it is standing
and not this bump's motion. Nothing caught it because `workflow::CI_STEPS`
has eleven entries and no `wolf fmt --check` among them: `cargo fmt
--all --check` gates the Rust and nothing gates the wolf. #17 leaned on
the premise in writing while predicting that wolf-lang#277's leading `else` would
move no std source byte; the conclusion held and the premise was already
false. Filed as wolf-std#21 with the list, not taken here — a 32-file
relay wants its own commit and its own gauntlet.

## 2026-09-10 — the std takes the release, and the runners stop staging (#17)

`wolf 0.2.8` -> `0.2.9` (`4c60946`), `lupin 0.1.28` -> `0.1.30`
(`08d787a`, conformance pin `2c03ed9`). The zero pairing gap #12
recorded as a first lasted one change: lupin 0.1.30's pin is an ANCESTOR
of the compiler's by fourteen commits, so the compiler leads the mirror
and `[lupin]`'s key is the only one of the four that does not name
`4c60946`. The fourteen are wolf-lang#279 — a `char` joining a `str`, and
`return` inside a closure — plus the catalog regeneration, the
`v0.2.8..v0.2.9` CHANGELOG and the release commit.

Eight deltas across the fifty-two-commit span were classified in
`tools.toml` before anything was measured, with the one to watch named
(wolf-lang#272's `[type.interp.*]`, every hole's rendering ruled byte for byte,
because this repository interpolates constantly) and the one predicted
to change no std source byte argued rather than asserted (wolf-lang#277's leading
`else`: the formatter still lays the canonical chain, the `wolf fmt` rule makes every
committed `.lu` a fixed point of it, and nothing here expects the
retired E0005). Registry `5c729e8` -> `4c60946` predicted 436 -> ~445,
+9; measured **436 -> 448, +12**, dropped 0, owners moved 0, key sets
diffed both ways, `[conf.anchor.ns]` byte-identical.

**The prediction missed by three, in two ways worth keeping.**
`type.closure` and `type.interp` are PARENT anchors that arrived with
their first children — a new leaf under a new parent costs two anchors,
not one — and `mem.list.pop` was read as an existing clause being ruled
when it is a first registration wearing an amendment's commit message.
Read the registry, not the commit message (F-0100), one more time.

**One ledger row moved in fifty-two commits, and the file it belongs to
had written the condition for it changes ago.**
`tests/str/byte_view_first_last.lu` went lupin `unsupported` -> `run`.
wolf-lang#274 rules `[mem.list.pop]` so the recoverable `List` reads
(`pop`, `get`, `first`, `last`) answer the `none` row and never fault;
wolf-interp#77 is that clause in the mirror, in lupin 0.1.30. The header
said: "when lupin grows the two methods this row goes to `run` on every
lane and the finding closes completely." It was measured RED before
`tests/ledger.toml` was touched. **F-0071 is closed on both machines.**

**`str + char` would simplify a std helper, and it is not taken.**
`std.strbuf`'s `push(mut b: StrBuf, c: char)` has a body of
`b.s = "{b.s}{c}"` — a string built through an interpolation hole for
exactly one reason, that `+` refused a `char` — sitting one function
below `push_str`, whose body is the `b.s += s` it would become. The
module's doc improves twice over. wolf-interp#78 is unmirrored at lupin
0.1.30, and a refusal in a std SOURCE file is not one `unsupported`
ledger row: it takes the whole of `std.strbuf` dark on that lane for a
reason that is a release date. F-0110's lesson, applied one change
before it could bill.

### The observation lanes, relit (wolf-std#16)

#14 lit `gates` and had to write a caveat beside its green: every
observation lane on every runner was DARK, so the lane gated the static
half and not doc truth. Both upstreams publish release archives keyed to
the pins now, so both jobs acquire the two binaries by digest — versions
read out of `vendor/tools.toml` so the next bump costs zero edits, digest
read off the asset GitHub reports and checked against the bytes that
arrived, a missing asset red by name — and **"CI green" in this repository
finally means what the local gauntlet means, including doc truth.**

421 doc-example blocks on three lanes, on three hosts: 1,263 wolf
programs per host on ubuntu and macOS, every one `exit(0)`. The 397-row
differential runs on every host. The ULP step's central claim — that the
drift is the HOST's libm against the committed reference and never one
implementation against another — is made somewhere other than the
author's box for the first time.

The budget was written before the run and committed with it, constant
term first. Both windows predictions fired and both are in
the findings register (in the history at `d651cf92`) with their dispositions; the numbers, and the one the
budget got badly wrong (the differential is 5.5x the doc examples, so
`rig` is the expensive job now and `gates` is the cheap one), are there
too.

**F-0115: the differential kills the ubuntu runner, and it did it twice
at the same test.** `std-test` went GREEN on `macos-latest` (29 min,
three lanes) — 397 tests, zero divergent rows, zero unstable rows, zero
slow skips, the differential's first green anywhere but the author's
box. On `windows-latest` it runs (two lanes; the native lane is dark
there for a FILENAME, wolf-std#18) and is RED on every lit run, for
reasons that are real and are wolf-std#20: `fs/fstat_rows` and
`net/reuse_port` diverge on the checked tier with the same observed hash
every time, and the two largest generated CAVP rows blow the 60 s
ceiling so their honest `unsupported` is never reached. On
`ubuntu-latest` the runner
received a shutdown signal at test 303 of 397, in BOTH runs of the
commit, at the identical test and at different elapsed times: one native
compile of `cavp_sha384_long.lu`, 1.69 MB of generated source and a
native-lane-only row. `continue-on-error` is no help — a runner shutdown
kills the job, so the advisory marker never gets to swallow anything and
the host would simply be red forever. So the differential is **not run
on ubuntu**, out loud, in a step whose whole content is the skip and
wolf-std#19, until the mechanism is known.

**What is required at the end of the change.** `gates` — lint-conventions,
gen-vectors --check, doc-examples, ulp — required on all three hosts,
after two green runs on three hosts at `4a98793`. `rig`'s acquire and
doctor: required on all three. `rig`'s `std-test`: required on macOS,
advisory on windows behind wolf-std#20, not run on ubuntu behind
wolf-std#19. `timeout-minutes` settles at 20 for `gates` and 75 for
`rig`, from the measurements rather than from the guess.

**And a correction kept rather than amended away.** This change recorded
the windows differential as GREEN before recording it as RED. The log
prints `std-test: 397 test(s); … divergent rows: 0` — a count of the
LEDGER's words, not a verdict — and then seven mismatches and
`xtask: RED`; the `continue-on-error` marker had already turned the job's
conclusion green, so nothing in the API contradicted the misreading. The
change had written a paragraph warning about exactly this two sections
earlier and it did not help, because the wrong line was in the log too.
The rule that would have caught it is narrower: **the verdict is the
process's exit, and its only spellings in a log are `GREEN`, `RED` and
`##[error]Process completed with exit code`.**

### Line endings (wolf-std#15)

`.gitattributes` gains `* text=auto eol=lf`, which every other
repository in this org has had and this one — the one whose gauntlet
compares generated `.lu` bytes — did not. **The normalization commit
changes no file content**: `git add --renormalize .` staged nothing but
`.gitattributes` itself, because this tree has only ever been authored
on LF hosts. What it changes is the windows CHECKOUT, and that is the
whole point: the first lit CI run had `gen-vectors --check` report all
65 generated files drifting on `windows-latest`, which is the signature
of a line ending and not of a content change. The vendored corpora keep
their `-text` exemption, below the new rule so the more specific line
wins; the CAVP `.rsp` files really are CRLF upstream and their hashes
are recorded.

## 2026-09-09 — the surface the runtime grew, and the clause stops being a hand-copy (#12)

The pairing gap is zero, and this is the first time it has been.
`wolf 0.2.6` -> `0.2.8` (`5c729e8`), `lupin 0.1.27` -> `0.1.28`
(`e465979`, conformance pin `5c729e8`). All four wolf-side pins now name
one commit: both binaries' own `--version` line 1, both `pin` keys in
`vendor/tools.toml`, and `vendor/upstream/PIN`. Every earlier entry in
that file records a gap and argues about its direction — `b0df3f3`'s
inversion, `42a0a4a`'s forty-two commits behind, `551357e`'s data pin three ahead
of the compiler. There is no direction to argue at `5c729e8`.

Seven deltas across the fifty-five-commit span were classified in
`tools.toml` before anything was measured, with the two places to look
first named: wolf-lang `1d628ff`'s new "no std root is configured" diagnostic
(unreachable here, because this repository IS the std root) and wolf-lang#269's
`str` refusal now naming the method (a rendering change, the `42a0a4a`
`6f57ee0` precedent). Neither moved anything. Registry `ed8f526` ->
`5c729e8` predicted 431 -> 436, +5, every one in `os`, nothing dropped
or moved, clause unmoved; measured exactly that, key sets diffed both
ways — added `os.fs`, `os.fs.fstat`, `os.net.io`, `os.net.nodelay`,
`os.net.writev`.

**`REGISTERED_NS` is zero namespaces behind, and wolf-std#10 said five.**
The filing was right when written and stale twice by the time it was
read: `fe997c1` took r09's `diag`/`ct`/`type`/`os`, `551357e` took wolf-lang#248's `sched`,
and `[conf.anchor.ns]` is byte-identical between `ed8f526` and
`5c729e8`. So the entry was never the work. The gate the issue asked for
in the same breath is.

Every admission check this rig had asked `vendor/upstream/anchors.json`
what the pin PUBLISHES. That is a different question from what the
clause REGISTERS, and the gap between them is invisible from the
registry side: a namespace the clause admits whose document has
published nothing reads as silence in `anchors.json` and as a
rejected-but-legal tag in `classify`. It is the half that cost `test`
seven weeks, appended upstream on 2026-08-11 and carried here at `6a317c5`,
with nothing in between able to notice — a reserved namespace publishes
no anchors for a registry gate to have an opinion about.

`vendor/upstream/spec/05-conformance.md` now ships beside the registry,
byte-verified against the submodule at the pin by `sync-pin`, and three
tests set-diff `REGISTERED_NS` and `FORWARD_NS` against the clause both
ways, over a parse guarded by its own negative control. wolf-interp did
this first at wolf-interp#65 (`2de528d`, wolf-interp#64); the parser here is the
same shape on purpose, so a clause change breaks both tracks the same
way. All four directions were captured RED before they were trusted.

**What the five hid, measured rather than recalled.** At `6ade878` the
four r09 namespaces published seventy anchors between them — `type` 24,
`os` 22, `ct` 14, `diag` 10 — every one a CI failure to cite here.
Sixteen `os.*` and sixteen `type.*` citations stand in this tree today
across ten distinct anchors, and not one could have been written before
the admission. F-0099 is the receipt: `6a317c5`'s six `[os.net.unix]`
witnesses carried the forward tag `std.net.unix` with the real clause in
a comment, which is a citation no gauntlet reads, and ten `ty.byte` tags
named a namespace the registry has never published. `sched` hid the
mirror image and hid it better — seven anchors declared by a document
nothing extracted, published by neither side, cited here zero times, and
invisible to every gate on both tracks for a year.

Three wrappers for the calls the runtime grew:

```wolf
pub fn writev(mut s: Socket, parts: List[List[byte]]) -> () ! {closed, io}
pub fn nodelay(mut s: Socket, on: bool) -> () ! {io}
pub fn fstat(mut f: File) -> Stat ! {not_found, denied, io}
```

`net.writev` is the response shape lobo asked for: a head and a body sent
as one write, gathered by the kernel, copied by nobody. `write_bytes` of
the concatenation puts the same bytes there and allocates the sum;
two `write_bytes` calls allocate nothing and cost two syscalls and — before
the nodelay default — a 40ms delayed-ACK stall on linux for the second.
Its rows are `write_bytes`'s minus `invalid`, because a
`List[List[byte]]` cannot hold an element outside `0..255` and a
signature should not declare a row no typed caller can reach.

`net.nodelay` exists so the default is stated rather than posture:
`TCP_NODELAY` is ON for every accepted or dialed stream, on every tier-1
host and every tier including the checked machine, because wolf-lang#254
measured what the other way costs — 40ms per request, 108x against nginx
on the same runner, for a program that did nothing wrong. What `off` is
for is written down too, since a setter whose other direction has no
stated use is a setter nobody should call: many small pieces that need
not be delivered individually, a throughput choice against a latency
default. `writev` is the better answer whenever the pieces are known
together.

`fs.fstat` answers the `[kind, size, modified_ms]` triple as a named
type. The builtin hands back a `List[int]`; a caller reading `got[1]` and
`got[2]` is a caller who can confuse them silently, where `st.size` and
`st.modified_ms` cannot be confused at all. The units are `fs.size`'s and
`fs.modified_ms`'s deliberately, so the handle's answer and the path's
compare with no conversion — which is what makes the call a substitution
rather than a second vocabulary, and what wolf-lang#261 was actually
about. Windows refuses to open a directory as a file, so `kind` 1 is
unreachable there; the difference is `fs.open`'s and it is stated where a
caller meets it, and the row witness asserts the disjunction rather than
picking a host to be right on.

**The prediction that missed, recorded with the miss.** All three
wrappers were predicted three-lane off the zero pairing gap: no witness
could carry `unsupported` for a release DATE, F-0110's whole class. Both
`std.net` rows are three-lane with byte-identical stdout across all
three, the first new os-tier calls to manage that on the change they
landed. The two `std.fs` rows are not, and the reason was never a date —
the reference machine has no filesystem at all by design and declines the
whole tier rather than mock it. A matched pin buys reach only where the
capability exists to begin with.

Census: 33 modules (+0), 596 `pub fn` in `std/` (+3), one new public type
(`fs.Stat`), 397 entry tests (+5), 397 ledger rows (+5). Every existing
ledger row unmoved, as predicted: the span's only behavioural commits are
`[os.net.io]`'s syscall-first and TCP_NODELAY-by-default, and both
clauses say in their own letter that nothing observable in the rows
moves. Nineteen `tests/net/*.lu` got faster and none changed verdict.

**And a doc example moved, which the same prediction said would not
happen.** F-0112: `std.net.write`'s example wrote `"one "` then `"two"`
and read 7 bytes in ONE call. Nagle used to coalesce two small writes
into one segment; `TCP_NODELAY` does not, and a read spanning the
boundary comes back short. The example had been green since `6338fec` and was
never correct — it was correct-by-Nagle, because `net.read(mut s, n)` is
one read of UP TO `n` bytes and never promised `n`. It is fixed to
`read_all`, `net.write`'s doc now says two writes are two segments and
points at `writev` and `read_all`, and `tests/net/segment_boundaries.lu`
pins the three segmentation-independent spellings while asserting the
bounded read as a disjunction, because asserting either half alone is
the defect itself.

The failure is load-sensitive: RED under the full gauntlet on a box
carrying sibling lanes, 40/40 green on an idle one and 30/30 under
synthetic CPU load at 11. Causation was measured rather than inferred —
the same shape is deterministic again once `net.nodelay(mut cli, false)`
puts Nagle back, using this change's own new wrapper as the probe. A
sweep for the shape rather than a fix of the one that failed found a
second site: `tests/net/stream_pieces.lu`'s header claimed "a read of
`n` returns exactly `n` while bytes remain", which was never true of
`read`; its assertions survive on alignment (each read asks for exactly
one write's length) and the header now says so. The TLS loopback witness
already loops to a known count and needed nothing.

The lesson recorded in `tools.toml` for the next bump: a clause
promising that no ROW moves is not promising that no timing-dependent
assertion moves, and this repository's executable documentation is full
of the second kind.

## 2026-09-08 — the spawn takes the set, and the first child this rig ever ran told on the docs (`551357e`)

`sched` is admitted, and the gate announced it before a human did.
Data pin `398e5f5` (v0.2.6) -> `ed8f526` (merge wolf-lang#248, wolf-lang#246):
`spec/07-schedule-points.md` ruled NORMATIVE and its seven anchors
published, 424 -> 431, additive, none dropped, no owner moved, verified
by diffing the key sets both ways. `REGISTERED_NS` takes `sched` as its
twelfth, in the same commit as the re-vendor, per
`[conf.anchor.ns.admit]`.

The red, captured with the new snapshot in place and the append not yet
written:

> the pinned registry publishes **7** anchors in namespace(s) `{"sched"}`
> that REGISTERED_NS does not admit — `[conf.tag.valid]` makes citing any
> one of them a CI failure here.

The data pin now leads the `wolf` binary's pin, which is legal.
`vendor/tools.toml` is unmoved, both binaries are where `fe997c1` left them
(`wolf 0.2.6` pin `398e5f5`, `lupin 0.1.27` pin `6ade878`), so the data
pin sits three commits ahead of the compiler that reads the data. Nothing
in the `398e5f5..ed8f526` span is runtime surface: it is `spec/07`'s
disposition, the anchor publication, upstream's own `NS_OWNERS` refactor
and one corpus tag. `doctor` reports the pairing and does not gate it
(F-0064, the two-moving-upstreams rule), and `sync-pin` verified
snapshot == submodule at the new pin. The inverse of this gap happened at
`b0df3f3`, with the reasoning recorded in `tools.toml`; this is the first time
it points the other way.

That is `fe997c1`'s replacement pin firing on its first real event, one pin
bump after it was written to replace a mock-backed one that was green and
always would have been. It was also the only source with the state right:
wolf-std#10's filed text said "five namespaces behind" (written before
`fe997c1` merged) and a correction said the work was one
entry. The issue was stale, the correction was right, and the gate
measured the count itself.

Added while the file was open, covering the direction
`[conf.anchor.ns.admit]` calls "silent on whichever side is permissive":
`every_registered_namespace_publishes_at_least_one_anchor`. A name in
this list that the registry publishes nothing for is an admission that
ran ahead of the clause, or a bump that stranded an entry. Neither
rejects anything, so neither can be found except by asking.

The inherit pair is whole at the std tier (wolf-std#9). `std.net` has
had the child half since `42a0a4a` (`adopt_listener`); `std.process` now has
the parent half:

```wolf
pub fn start_with(c: Command, inherit: List[net.Listener])
    -> Child ! {unsupported, not_found, denied, io}
```

The set is an argument to the spawn; the `Command` does not hold it.
That is the question `42a0a4a` asked, answered by the consumer that needed it
from real code (lobo) and built here as answered. The argument is
lifetime: a master binds its listeners once and keeps them for life
because a replacement worker must inherit the same socket, then spawns
worker 1, worker 2, and re-spawns worker 2 after a `kill -9`. The set is
a property of the master and each spawn is an event that borrows it; a
builder that accumulated one would have to be reset per spawn, and one
reused across spawns would hand a stale descriptor down. The measurement:
one `List[net.Listener]` binding serves two spawns, and the listener
still answers `port` and still closes afterwards.

The tier-split reasoning that made lobo decline the net half is the
reason to build this one. lobo's reason (2) for staying on the builtins
was that the inherit pair split across tiers while the parent half was
unwrapped. That was an argument about a gap, and `start_with` closes the
gap. The handshake no longer crosses tiers: parent `process.start_with`,
child `net.adopt_listener`. lobo's other two reasons are untouched and
its loop stays raw-fd, as it said; this surface is for the next consumer.

The parameter is `List[net.Listener]`, where `net.wait` went the other
way with `List[int]`: `wait`'s ready set mixes listeners and streams and
wolf has no sum type that can hold both, so it had no typed container to
take. An inherit set has one, since the only thing a child can do with a
handed-down descriptor is `adopt_listener`, so the unwrapping belongs in
std. If a pin ever grows an adopt for connected sockets the container
question reopens with the same language dependency `wait` is waiting on,
and the two should be answered together.

This change has the first test in this repository that runs a parent and
a child. In `tests/process/prefork_handoff.lu` the parent binds an
ephemeral loopback listener, spawns itself (`os_exe`, wolf-lang `17ba766`) with the port
as its one argument and the listener as its one inherit entry; the child
adopts descriptor 3, true by position, reads the port off what it
adopted, and exits `0` only if the two agree. It also witnesses a promise
about absence that nothing in either repository had witnessed: with one
entry in the set, descriptor 4 is not adoptable (`io`), which is
`[os.proc.inherit]`'s "nothing above `2 + len(inherit)` is open in the
child that the runtime put there". Two negative controls ran before it
landed and both behaved: a port one digit off makes the child exit `7`,
and an empty inherit set makes its `adopt_listener(3)` answer `io`.

F-0066's happy path is witnessed for the first time. All three legs came
off: `os_exe` (wolf-lang `17ba766`) retired the first at `7175949`, and `42a0a4a` + `551357e` gave the
child something to do that the parent can verify, which is what "a
program that spawns itself must tell the child from the parent" was
asking for. What remains is bounded: the witness is native-only, for two
measured reasons.

F-0111, and the child told on the docs. `std.process`'s header has said
since `f1f7c5a` that a child's stdio is "CLOSED at this pin", wired to the
host's null device, so "neither its output nor its diagnostics reach the
parent's streams". That is false on both executing lanes: a self-spawned
child's `print` lands in the parent's stdout natively, and on the checked
lane the child's own usage line lands on the parent's stderr. Both spawn
builtins, empty set and non-empty. The claim survived four changes
because nothing here could check it (F-0066 says no test could run a
child), so it was prose over a dark lane, and the first test to light the
lane caught it while doing something else. F-0065 stays open with a
changed shape: inheriting is not capturing, so `output(c)` still has
nowhere to read from. But "nothing it writes is visible to this program"
is the sentence a caller plans around, and a library spawning a helper is
putting that helper's chatter into its caller's streams. Filed
[wolf-lang#256](https://github.com/wolffe-lang/wolf-lang/issues/256):
`[os.proc]` states no stdio posture at all, and `[os.proc.inherit]`'s
"descriptors 0, 1 and 2 are the spawn's ordinary stdio" is the only
sentence in the spec that touches it, and "ordinary" does not decide the
question. The same filing carries a second measurement: under an
interpreter `os_exe` names the interpreter and not the program, which is
why a self-spawn witness can only be native.

The retracted-sentence lint gets its second use, and ends a second rotted
clause. `fe997c1` wrote one for `net.accept` after a clause rotted with the
call that falsified it thirty lines below. `net.adopt_listener`'s clause
said "There is no `std.process` half of this pair at this pin", true when
`42a0a4a` wrote it, false the moment `start_with` landed, and invisible to
every gauntlet because the two halves live in different modules.
`the_inherit_pair_names_itself_from_both_ends` lints both clauses: each
must name the other's function, and `start_with`'s must keep saying the
six things `[os.proc.inherit]` promises that a signature cannot show.

Also: `std.process`'s "lanes" paragraph is corrected against the ledger.
It claimed the native rung refused the whole module, which wolf-lang `3f4a007`
(`1b149ba`) made false four changes ago. And `run_with` joins the
reviewed-absent list, because the only reason to hand a listener down is
that the child goes on serving, and a call that blocks until the child
exits serves nobody.

## 2026-09-07 — the waiver retires, and so does the pin that could not see it (`fe997c1`)

F-0099 is retired, and the red came first. wolf-lang v0.2.6
(`a369b22`, [#239], and [#165], this repo's own filing, the same gap
filed twice ten days apart by two lanes that never found each other)
appends `diag`, `ct`, `type` and `os` to `[conf.anchor.ns]`, on #120's
precedent: additive, nothing renumbered, `[conf.anchor.stable]`
untouched. An anchor's namespace is its leading segment, so moving the
anchors would have renumbered 71 published ones and dragged 3,273
citations across nine repositories with them, against one paragraph. A
new `[conf.anchor.ns.admit]` writes down the rule the four misses shared:
a namespace is admitted in one change or not at all, and the gap is
silent on whichever side is permissive.

The red, captured at the v0.2.6 snapshot with `REGISTERED_NS` still at
seven:

> the pinned registry publishes **71** anchors in namespace(s)
> `{ct, diag, os, type}` that REGISTERED_NS does not admit —
> `[conf.tag.valid]` makes citing any one of them a CI failure here.

71 is upstream's own count at the same head, reached from the other side.

The pin `6a317c5` armed for this did not move. It was measured first:
`f0099_the_four_unadmitted_namespaces_still_fail` was green at that same
snapshot, with the gap already closed upstream. Its failure message said
"has `[conf.anchor.ns]` admitted its namespace? Then retire F-0099", and
it could never have asked, because it asked a hardcoded two-anchor mock,
where `classify("os.net.unix")` errs whether `os` is unregistered (the
gap) or registered-with-no-such-anchor (the mock). A gap pinned against a
mock cannot see the event it pins, and the failure message reads like a
gate while being none. The replacement asks the pinned registry
(`every_published_anchor_sits_in_a_registered_namespace`) and reds at the
next bump that publishes an unadmitted namespace, which is
`[conf.anchor.ns.admit]`'s downstream half.

The bill `6a317c5` said would come due is paid in the same commit. Seventeen
files now cite the clause they hold instead of a stand-in: the six
`[os.net.unix]` witnesses; ten `ty.byte` -> `type.byte`; `6550ed6`'s char
surface citing `type.char.cast` / `.interp` / `.order` beside
`mem.str.chars`; and `42a0a4a`'s four os rows citing `os.net.wait`,
`os.net.listen.opts`, `os.proc.inherit`, `os.cpus`. `ty` stays reserved,
and it is reserved-and-used here where upstream calls it
reserved-and-unused: `ty.match.exhaustive` and `ty.method.receiver-mode`
name clauses no document has written. Withdrawing a reservation is the
one direction that can reject legal input, and those two tags are the
concrete reason to leave it standing.

F-0110 retires one release earlier than its own letter said, and the
letter is the lesson. lupin 0.1.26 -> 0.1.27 (lupin 0.1.27, pin `982f857` ->
`6ade878`). F-0110's exit was written "the first lupin conforming past
`6ade878`"; 0.1.27 conforms at `6ade878`, and that is enough, because
`6ade878` is v0.2.5, the release the builtins land in. The written
condition was a proxy for the one that mattered (has the reference
machine been shown these calls) and it was off by a release.
Re-measuring beat re-reading it. Four of the five rows flip
`unsupported` -> `run` at first sight against `42a0a4a` bodies untouched by a
character (the F-0049 pattern): `net/listen_with_default`,
`net/reuse_port`, `net/wait_readiness`, `os/cpus`.
`LUPIN_TIER_WAIVERS` empties for the third time in its life.

The fifth row did not move and its word now means something else.
`net/adopt_rows.lu` stays `lupin = "unsupported"`, but the new machine
resolves the call and declines it, `x-unsupported: "listener
adoption in checked execution"`, the checked machine's own construct
string verbatim,
for the checked machine's own reason. The word is identical; the reason
moved from a calendar to a stated posture. No ledger diff can show that
motion, so it is written into the ledger's `42a0a4a` block.

The mechanism leaves a gate behind it. Nothing in `doc_examples.rs` could
have noticed a waiver going inert: `tier_waived` fires only on
`Unsupported`, so a lane that starts running makes the entry silently
dead while the list goes on asserting a refusal that no longer happens.
Both previous emptyings (`1448604`, `54764c1`) were caught by a human at a bump.
This change adds `waiver_fired`, so a waiver that never fires is a red
that names itself, wolf-lang#177's lesson mechanized on this side, the
same gate lupin 0.1.27 built for `differ::retired_waivers`.

wolf-std#8 is this rig's own clause bug, fixed with a gate on the prose.
`std.net.accept`'s clause said "There is no non-blocking accept and no
way to poll … waits forever". Written at `6338fec`, true then, and false on
both halves by the time lobo read it: `42a0a4a` landed `net.wait`
thirty lines below it in the same file, and wolf-lang#242
(`[os.net.accept]`, new at v0.2.6) bounded the park. The clause now says
what the upstream clause says: an armed deadline bounds the call,
`net.wait` is the poll answer, a readiness wake is no claim, and a lost
race re-waits against the same budget and answers `timeout`, which on N
hands is the normal outcome for N-1 of them. `set_listener_deadline`
gains the second line lobo asked for: on a shared listener callers arm
the deadline as the ordinary mechanism.

Two witnesses keep them from drifting again, since no gauntlet reads
prose: `net_accept_clause_agrees_with_os_net_accept` lints the clause for
the two retracted phrases and the five it must keep, and reds if
`os.net.accept` ever stops being a published anchor at the pin; and
`tests/net/accept_bounded_and_pollable.lu` proves the three live
sentences on three lanes, that a listener can be polled before it is
dialled, that an armed budget bounds the park, and that a `timeout`
leaves the listener unharmed, the property the losing hand depends on. A
rig running one program cannot lose a race (that witness is upstream's
`corpus/net/accept_race.lu`); it can show that going round the loop again
costs nothing.

The pin was classified before it was measured. `6ade878` (v0.2.5) ->
`398e5f5` (v0.2.6), 5 commits under two merges. #239 MECHANICAL upstream
/ BEHAVIOURAL for this rig's CI gate; #242 BEHAVIOURAL; #243
DIAGNOSTIC-ONLY. All three were predicted to move no `.lu` behaviour and
no ledger row, and all three measured that way; every ledger row that
moved this change moved on the lupin bump. Anchors 422 -> 424, key sets
diffed both ways (F-0100/#177): added
`{conf.anchor.ns.admit, os.net.accept}`, dropped `{}`, owners moved
`{}`. The prediction missed one, and the miss is recorded here: +1 was
predicted from #239's own commit message and +2 measured, because #242
publishes an anchor as well as changing behaviour. A spec delta
classified as behavioural is still a registry delta, and the both-ways
diff caught it.

Read the version off the machine. The lane opened with a written claim
that wolf v0.2.6 pairs with lupin 0.1.26. It does, the pairing line says
so, and the machine was running 0.1.27, because lupin 0.1.27 shipped after r09
cut the tag. `--version` is the source (F-0064: the pairing line is
reported, never gated).

wolf-std#6 is closed as delivered, with the residue split into its own
issue. Everything #6 asked for at the std tier shipped at `42a0a4a`,
including the §12 row question it raised in passing (`listen_with`
declares `exists` for a bind a sibling holds). lobo declined to call the
surface for three reasons of its own: a raw-fd serving loop, the inherit
pair splitting across tiers, four pure delegates. Those are reasons a
consumer does not call a surface, and none of them says the surface is
missing. The one unmet piece, the `std.process` half of the inherit pair,
is wolf-std#9, carrying lobo's answer to the shape question `42a0a4a` asked:
the inherit set goes on the spawn and not on a `Command` builder, because
the listener set is a property of the master and each spawn borrows it,
and a `Command` that remembers descriptors is a `Command` that can hand
a stale one down.

[#239]: https://github.com/wolffe-lang/wolf-lang/issues/239
[#165]: https://github.com/wolffe-lang/wolf-lang/issues/165

## 2026-09-06 — the words came true: ten stale rows, a pin bump, and the server surface (`42a0a4a`)

The bump lands all three wolf-side pins on one sha again. `982f857`
(v0.2.4) → `6ade878` (v0.2.5), 42 commits: the binary's own `--version`
pin, `vendor/tools.toml` and `vendor/upstream/PIN` (with the submodule at
the same commit) all read `6ade878`, and the native rung is lit at it.
Anchors 417 → 422, `+5 / −0` with both directions checked: `os.cpus`,
`os.net.listen.opts`, `os.net.wait`, `os.proc`, `os.proc.inherit`. The
drift was predicted in writing before any measurement, and the prediction
held: wolf-lang#240's five builtins are new surface that no std file could have
been calling, so zero existing ledger rows moved on any of the three
columns. The one commit in the span with power to move a row, `6f57ee0`,
a diagnostic underline clamp (#238), was named in the prediction as the
first place to look, and it moved nothing, because the wolfc column's
vocabulary is an error code and directives read program output instead of
compiler stderr.

wolf-std#7: the red came first. lupin 0.1.25 → 0.1.26 (wolf-interp
`v0.1.26` = `5e774a2`), installed fresh-inode (132528014 → 135873958).
The gauntlet was then run with not one word of the ledger touched, and it
was red on ten rows: eight `divergent(…)` carriers saying *the divergence
moved*, and two corpus twins saying *deeper than the ledger claims*. Only
then were the words rewritten. The lupin 0.1.26 change closed wolf-interp#62,
making the byte's domain a resolve-time refusal and not only the type
name, so all ten directives (`check: fail(E0401)`, `phase: typecheck`)
are satisfied and all ten rows become `run`. `divergent(…)` returns to
zero carriers, the second time in its life and the second time it retired
on a release as designed. A ledger edited before the measurement would
have gone green and shown nothing.

Two of the ten went unpredicted, and the miss is recorded here. The
prediction said the two corpus twins would not move, reasoning that lupin 0.1.26
had described a change of mechanism in them and not of observed word.
That was wrong: a program refused at `typecheck` never reaches the tier
that was declining it, so `unsupported` became `run`. A row's word is
what the runner observes, and the mechanism story does not set it.

The brief was wrong about the machine and the issue was right. The lane
was told "the machine already runs wolf 0.2.5 and lupin 0.1.26 —
verify, don't rebuild". `wolf` was 0.2.5 and was left alone. `lupin` was
0.1.25, and wolf-std#7's own text said so. A lane that had trusted the
brief would have measured against 0.1.25, seen green, and closed #7 as
needing no work. The verification is what paid.

Four new std surfaces sit over wolf-lang#240's builtins, and all four house
shapes `6a317c5` named survived contact with the runtime unchanged:

- `net.listen_with(addr, opts) -> Listener ! {unsupported, exists,
  denied, io}` with `ListenOpts { reuse_port, backlog }` and
  `listen_opts()`. An acquisition call: it answers the ordinary
  `Listener`, so `port`, `accept`, both deadlines and `close_listener`
  come free. `listen`'s own row stays `{io}` because its lowering
  coarsens, which is the one real reason to prefer this call even with
  default options.
- `net.adopt_listener(fd) -> Listener ! {unsupported, io}`, the child's
  half of descriptor inheritance. `close_listener` closes an inherited
  fd, and an adopted `AF_UNIX` listener leaves its path in place, since
  unlinking belongs to the process that bound it.
- `net.wait(fds, deadline_ms) -> List[int] ! {io}`, readiness over a
  set. An empty list is a successful answer. It takes raw descriptors
  because a ready set mixes listeners and streams and wolf has no sum
  type that could hold both at this pin.
- `std.os.cpus() -> int ! {io}` in a new one-function module. It
  propagates `io` and never defaults to 1, so a program resolving
  "workers auto" can say it did not learn the number.

F-0110 is the first lane word this repo has owed to a release date.
lupin 0.1.26 conforms to `982f857` = v0.2.4; wolf-lang#240's builtins land in
v0.2.5. The reference machine has never been shown the new calls
(`unsupported: \`os_cpus\` does not resolve`). So all six new witnesses
carry `lupin = "unsupported"` for a calendar reason, and three
doc-example blocks re-arm `LUPIN_TIER_WAIVERS`, the mechanism whose own
doc predicted this case and said it would cost "a finding name, not
plumbing". It is no `divergent(…)`: the machines agree about the
program's meaning, and one has not been given the program. Retires at the
first lupin past `6ade878`, touching no test.

`net/adopt_rows.lu` is the most uneven row in the repository, and every
column has its own reason: lupin is F-0110's calendar; the checked
machine refuses adoption in its own clause, since it is the `wolf` binary
interpreting a program, so a descriptor handed to "the program's child"
would go to the compiler's child; and the native lane measures the four
`io` refusals. The adoptable case is unreachable in a rig with no parent
process, and the file says so instead of faking one.

`reuse_port` pins two guarantees and leaves a third alone. The witness
asserts that every dial is accepted by some member and that the survivor
takes every dial after the others close; which member takes a given dial
is never asserted. linux distributes by a 4-tuple hash, macOS hands every
SYN to the newest bound socket, and a witness that pinned either would be
pinning a host's scheduling as if it were the language's contract.

A near-miss, published here. Probing the inherit pair with `wolf
run --checked` answered `io` and `spawned`, which reads as a flat
contradiction of `[os.proc.inherit]` and was one step from being filed
upstream. `wolf run --checked` runs the native build and is not the
checked machine. Under the rig's own `wolf conform-run --checked` both
calls refuse with the construct named. The clause is correct in every
particular.

Residues, re-probed at a pin whose span contains a compiler (`6a317c5`'s did
not): chars-pairs `List[(int, int)]()` refused at its eleventh
consecutive pin; F-0096 verbatim; `in(r)` unmoved on both wolf rungs, and
lupin's wording compared against `6a317c5`'s recorded string instead of the
bare verdict, as `6a317c5` instructed, byte-identical. A `str` still charges
no named region's ledger on any tier. F-0103 re-probed and unmoved, with
the probe asserting that it took the row (`alpha:0`), the check `b0df3f3` paid
for twice. wolf-lang#201 is OPEN.

F-0099 re-counted: four namespaces, 70 anchors (was 65), and all five of
this change's new anchors landed in `os`, the namespace `6a317c5` already
could not cite. None of the six witnesses may name the clause it conforms
to; they carry `std.net`/`std.os` forward tags instead.

## 2026-09-03 — the socket surface: a second address family, and a lane nobody predicted (`6a317c5`)

No bump, and the prediction for that was written first. `b0df3f3`'s second
bump left all three pins on one sha and installed the interpreter that
matched it, so this change opened against `wolf 0.2.4 (wolfgang, pin 982f857)`,
`lupin 0.1.25 (pin 982f857)` and `vendor/upstream/PIN 982f857`, the
one-sha invariant, held through a change that adds a module. Both of the contract's either/ors resolved to their second arm,
checked twice each: wolf-lang#240 item 1 has not merged (wolf-lang trunk is
`1323c4e` at both readings; `net_listen_with`/`os_spawn_with`/
`net_adopt_listener` do not exist at this pin), so
`std.net.listen_with`/`adopt` is not written and the ask stands on
wolf-std#6; and lupin 0.1.26 did not tag (`wolf-interp` is at `ae34115`, newest
tag `v0.1.25`), so the eight byte-domain `divergent(…)` rows citing
wolf-interp#62 stand verbatim, shown unmoved by the run, since a
divergent row that stops matching its observation is a red here.

`std.net.unix` is two functions, and that is the module.
`unix.listen(path) -> net.Listener ! {unsupported, exists, not_found,
denied, io}` and `unix.connect(path) -> net.Socket ! {unsupported,
refused, not_found, denied, io}` over `[os.net.unix]` (wolf-lang#236,
wolf-lang#227). They return `std.net`'s own types, so `accept`, the str
and byte read/write pairs, both deadlines and both closers serve a unix
socket call for call, measured over a socket path. It is a separate
module because wolf has no overloading and `listen` cannot mean two
things in one (§1, the `std.math.float` rule). Two `std.net` functions
behave differently on a unix value and both now say so: `port` is `io` (a
path has no port) and `close_listener` unlinks the path.

The finding of the change is a lane word. Every os block in this ledger
has the same shape, the wolf rungs run it and lupin declines the
capability, and the prediction written before the first probe was a
two-lane module, because the reference machine has no filesystem. lupin
0.1.25 serves the whole family. A unix socket is a host object the
machine asks the host for, never a file it has to read. Four of six
witnesses are three-lane; the other two assert about the path with
`fs.exists`/`fs.move_file`, which is what lupin declines. Its one named
limit is a path that climbs out of the working directory (`unsupported`,
wolf-interp#18 item 6), a spelling §14's relative-path rule already
forbids, and `sun_path`'s ~104 bytes on macOS is the second reason to
keep that rule.

F-0109: the rig stages one directory for three lanes, and the machine
with no filesystem is the one that left a file in it. A red found it, the
first gauntlet failing on two rows, `exit(3)` where `exit(0)` was
expected. lupin resolves bodies lazily, so `unix.listen`, a call it
serves, created a real socket file before the next line's `fs.exists` was
declined, and wolfc's bind then answered `exists`. Every previous
capability module made the two facts coincide (no fs, so no file); this
one separates them, because the call that creates the file is a `net`
call. The fix is the practice the module already documents, the owner's
idiom `if fs.exists(path) { fs.remove(path)? }` on the first line, so the
refusal now lands before the bind.

One row std does not promise, and it came from reading somebody else's
tests. A dial of a path that is not a socket at all is neither of the
clause's two dial cases: macOS answers `ENOTSOCK` → `io`, linux answers
`ECONNREFUSED` → `refused`. A CI runner surfaced that during lupin 0.1.25, after
every developer machine had agreed on `io`, and wolf-interp's own
`net_unix.rs` now accepts either. std adopted the posture instead of
pinning macOS: when the tag is the kernel's and the kernels disagree,
promise the class and leave the member open. It is a row and never a
trap, and `rows.lu` pins the four rows the clause rules and leaves the
fifth alone. `denied` is the other edge: measured out of band on all
three lanes (a mode-000 directory, at bind and at dial), declared in both
signatures, and with no hermetic witness because there is no `chmod`
builtin.

F-0103 re-probed at `982f857` and unmoved, predicted from a span with no
`.rs` in it. f18/f19 are character-identical but for a loop bound: the
one whose row is taken is `unsupported — control flow in an argument` at
`mem` on the checked lane, and the one that does not take it runs on all
three. wolf-lang#201 stays OPEN and the sharpened warning is repeated on
its thread. Residues at their tenth pin: the chars-pairs tuple list and
F-0096, both refused verbatim; `in(r)`'s wolf-rung reading is
re-confirmed, and lupin's wording moved (a better sentence, same verdict,
recorded so the next re-probe compares against the right string); a `str`
still charges no named region's ledger on any tier.

F-0099 re-counted at four namespaces, and the bill came due. The pinned
registry publishes 417 anchors in eleven namespaces; `[conf.anchor.ns]`
admits seven. `os`, `type`, `ct` and `diag` are outside that seven, so
this change implements `[os.net.unix]` and none of its six witnesses can
cite the clause it conforms to. Filed upstream as wolf-lang#239 on
the #120 precedent; the rig now pins the gap as a unit test whose
failure message says to retire F-0099. One lag in the other direction is fixed
here: `test` was reserved by the clause at wolf-lang `dae8ea0` and this rig's
`FORWARD_NS` never followed.

`cargo xtask ci`: GREEN, exit 0 over the committed tree. 382 tests
(376 -> 382), 719 forward tags, 204 conservatism entries, 0 unstable, 0
slow, 8 divergent (the same eight); doc-examples 414 blocks GREEN, +0,
a designed zero, because §4's one-module note leaves this module prose
examples and the reason is on both functions; ulp 200 rows GREEN on all
three lanes.

## `b0df3f3` (second bump) — 2026-09-03 — the rename, the second gate, and the release that opened it

Second bump, same day. lupin 0.1.23 -> 0.1.25 (lupin 0.1.25 ships `[type.byte]`
in the mirror) and wolf `0.2.3+dev.4230b00` -> the v0.2.4 tag
(`982f857`), data pin with it, five commits whose diff touches eight
files and no `.rs` at all. Drift was predicted at zero from the wolf half
over a span with no compiler in it, and measured zero: anchors 417 ->
417, +0/-0 with the vendored snapshot byte-identical (the first bump here
where only `PIN` moves), corpus 511 -> 511.

All three pins read one sha for the first time in this repository's
history: wolf's, lupin's and `vendor/upstream/PIN` are all `982f857`.
`3d24c59` pulled them apart, `f062b17` suspended the invariant, `e01bddd` restored it
between the binary and the data pin, and this change adds the
interpreter. The dev stamp retires with it: v0.2.4 is the first tag that
carries wolf-lang#229 and wolf-lang#236 together, so the `+dev.<commit>` mechanism r03
built for this gap lasted as long as the gap did. wolf's pairing line
still names `lupin 0.1.24 … pin 3befc3e` (r07's release-time pairing
record) against an installed 0.1.25, reported and not gated (F-0064).

F-0108 closes one day after filing, by the release it named as its own
exit. 181 of 181 dark rows returned (122 exit / 48 unsupported / 11
trap), 87 of 87 doc blocks returned, zero residual refusals, and not one
lane word in `tests/ledger.toml` had to be corrected for any of them. A
ledger left wrong on purpose, with its own block note naming the count
and the cause, needed no repair when the cause left.

What remains is eight rows with a legal word. lupin 0.1.25 has the byte
type without the byte domain, so `push(256)` into a `List[byte]` still
stores 256, and where both compilers refuse at typecheck the interpreter
runs the program. That is `divergent(…)`, F-0098's word, used outside the
take-mode pair for the first time: five `divergent(exit(0))`, two
`divergent(exit(1))`, one `divergent(trap(assert))`, plus two ordinary
`unsupported`. Filed as wolf-interp#62 (lupin 0.1.26's). `hex`'s `byte_digits`
assert is the one to read twice: unreachable on both wolf lanes and still
firing under lupin, so a sentence that was true of the compilers and
false of the reference machine now lives in the divergence ledger instead
of in an unchecked claim.

`cargo xtask ci`: GREEN, exit 0. 376 tests, 700 forward tags, 201
conservatism entries, 0 unstable, 0 slow, 8 divergent; doc-examples
414 blocks GREEN; ulp 200 rows GREEN on all three lanes.

## `b0df3f3` (first bump) — 2026-09-03 — the rename, and the second gate

Binary and data pin move together, 31170d1 -> 4230b00 (20 commits),
`wolf 0.2.3+dev.4230b00 (wolfgang, pin 4230b00)`, the one-sha invariant
held. lupin stays at 0.1.23, now 71 commits behind wolf's own pin.
Anchors 415 -> 417 (+2/-0, `os.net` and `os.net.unix`, #227's, key sets
diffed both ways with nothing dropped); corpus 499 -> 511.

This is the first bump in this repository's history whose drift
prediction was not a zero, and the non-zero was expected. wolf-lang#236
(wolf-lang#231) moves the eight byte builtins (`str.bytes()`,
`str_from_utf8`, `fs_read_bytes`/`write_bytes`/`read_chunk`/`write_chunk`,
`net_read_bytes`/`write_bytes`) from `List[int]` to `List[byte]`, and
every one of std's sixteen byte-tier functions is a thin wrapper over
one of them, so the pin refuses the library that was written against
the old signatures. 198 sites / 45 files were predicted from #231's own
count; 149 E0401 sites over 35 files were measured at the bump, and 910
sites over 172 files once the modules were repaired and the tests could
be reached. The two numbers answer different questions; the first is a
floor, because a refusal inside a module aborts the program that imports
it before the compiler can see the test's own sites.

The rename covers 233 signatures across 19 std modules and 166 test
files. `std.bytes`, `std.fs` and `std.net` are pure renames, with no
executable cast entering them, because `read_bytes` is still
`fs_read_bytes(path)?`, `from_str` is still `s.bytes()` and `to_str` is
still `str_from_utf8(b)?`, as F-0106 said they would be. The 430
`as byte` and 225 `as int` casts the rename spells are concentrated in
the modules that do arithmetic on octets (`p256` 176, `curve25519` 72,
`x.tls.client` 49), where they are `[type.byte.op]` making an operator's
result type explicit and converting no representation; `x.tls.cert`, a
DER parser of 15 signatures, took none at all. Five private
`require_byte` ingestion guards are deleted, four of them the module's
one recorded constant-time exception carrying the words "it leaves with
F-0035's real byte type" in its own header: the digest, cipher and ladder
paths now have no value-dependent branch, a constant-time improvement the
type paid for.

The headline: 16.0x -> 1.00x, on both tiers, at the io sites. Measured
through `std.fs` and not synthetically: write a payload, read it back
inside a fresh region, read `budget.charged(r)`:

| payload | before (checked / native) | after (checked / native) |
|---|---|---|
| 1,024 | 16,384 / 16,368 | **1,024 / 1,072** |
| 4,096 | 65,536 / 65,520 | **4,096 / 4,144** |
| 16,384 | 262,144 / 262,128 | **16,384 / 16,432** |
| **65,536** | **1,048,576 / 1,048,560** | **65,536 / 65,584** |

Better than the contract's own 2.0x prediction, and the reason is wolf-lang#236's
and not this library's: a producer mints at exact capacity through one
memcpy, so it pays no growth history, and the native residue is
`payload + 48`, one list header, constant from 1 KiB to 64 KiB. A list
the program grows by `push` still costs `2 x payload +
48` natively and
the payload under `--checked`, so `std.mem.budget`'s 16x caveat
retires
to one sentence: read a buffer with a producer and you pay the payload;
build one by pushing and you pay it twice on the tier that ships.

F-0104 and F-0106 close. Every prediction F-0106 made about the
substitution-after-the-builtins-move holds, including the ones about
call-site shape. F-0107 closes too: a consumed `for b in s.bytes()` walk
over 65,536 bytes now charges 0 on all three lanes, where the checked
machine charged 1,048,576 (wolf-lang#232 paid).

F-0108, and the rename cannot merge yet. `lupin 0.1.23` refuses
`as byte` with `fail(E0301)` at `resolve`, so its byte tier never
narrows. Measured over the renamed tree: 181 of 376 rows answer
`fail(E0301)` under lupin (134 ledgered `run`, 47 ledgered
`unsupported`), plus 87 of the tree's 414 doc-example blocks. Three
independent gates in this repository refuse to record that and all
three are right: the ledger has no lupin word for a static rejection,
and `divergent(…)`'s vocabulary runs one way only, a word for "the
compilers reject and the interpreter runs" with no mirror;
`doc-examples` rules that a static rejection on the reference machine
is a doc bug, and its waiver list waives an `unsupported` verdict and not
a refusal; and §9/§12's three-lane parity is what both exist to enforce.
Nothing is bent. The lupin ledger column is left alone with the
count, the cause and the module breakdown in capitals at the top of the
file, and the branch is gated on lupin 0.1.25 (its deliverable,
not tagged when this was written). `e01bddd` refused this change because the
producers were missing; this change makes it and finds the second gate.

Ten witnesses moved with their contract, on the `299df32` precedent: seven
`non_byte_trap.lu` files, `hex/encode_non_byte_trap.lu` and the two
`invalid` row witnesses pinned a runtime consequence of the 0..255
element contract that the type now holds, so each keeps its program,
moves its directive to `fail(E0401)` at `typecheck`, and drops the part
of its name that promised the old outcome (`…_trap.lu` ->
`…_refused.lu`). `invalid` stays declared on both byte writes, #231's own
posture adopted verbatim: the vocabulary is stable, an FFI caller's
wrong-width list still earns it, and typed code can no longer reach it.

F-0103 is re-characterised, and four changes of "minimal shape" were
probe artifacts. Two programs differing only in a `while` loop's bound,
neither passing a literal, split: the one whose row is taken is
`unsupported — control flow in an argument` at `mem`, and the other runs.
The callee consuming the row (`e01bddd`'s sharpening), the genericity and the
module boundary are all irrelevant; `e01bddd`'s own control probe refuses once
its argument raises. The checked lane's refusal follows a path and not a
shape, which makes `unsupported` a property of an execution, so a corpus
that never takes the row reports the lane green for code it cannot run.
Posted to wolf-lang#201.

One upstream crash found and filed: a compile diagnostic on a very
long source line panics the wolf driver in its human renderer
(`wolf_diag::render::render_line`, `str::repeat` capacity overflow), so
the process dies with exit 101 and emits no record. It cost this change
a silently-skipped row in two scans, because a panic prints no
`error[` line for a scanner to find.

Residues, re-probed at `4230b00`: the chars-pairs tuple list is refused
at its ninth consecutive pin; F-0096 (`s.get(0..^2)`) verbatim;
`in(r)` unmoved (with a correction to `e01bddd`'s reading of which arm
answers); `reserve(n)` unmoved and now priced at 65,536 ledger units on
a 64 KiB native buffer; a `str` still charges no named region's ledger
on any tier.

## 2026-09-02 — the byte tier is bytes, and it cannot be yet (`e01bddd`)

The wolf binary advances 51 commits, the largest span this repo has
crossed in one bump, to a dev-stamped trunk build,
`wolf 0.2.3+dev.31170d1 (wolfgang, pin 31170d1)`, and the data pin comes
back to meet it at the same sha, restoring the one-sha invariant `f062b17`
suspended. The version stays 0.2.3 (r07 moves the tag), and the binary is
a dev build instead of the v0.2.3 tag because the tag cannot compile a
byte: `v0.2.3` = `3befc3e` sits twelve commits before wolf-lang#229, and its WIR
lowering refuses `Prim::Byte`, confirmed on the installed tag build
before it was replaced. lupin stays at 0.1.23, whose conformance pin is
now 51 commits behind wolf's own. Drift was predicted at zero and
measured zero over 376x3, the fourth consecutive empty drift list and the
first defended against a compiler that moved: anchors 411 -> 415 (+4/-0,
the `[type.byte]` family, key sets diffed both ways), corpus 490 -> 499.
Every `unsupported` record in the tree gained wolf-lang#219's
`x-unsupported-construct`/`x-unsupported-span` keys, 124 records changed
shape, and none could move a row, because this rig's record parser reads
a closed key list.

the `byte` type is in the language, this library measured what it is worth,
and the signatures stay as they are. A 64 KiB buffer as `List[byte]`
charges 131,120 native and 65,536 checked where the same buffer as
`List[int]` charges 1,048,560 and 1,048,576: 16.0x -> 2.0x native,
16.0x -> 1.0x checked, linear at every size from 1 KiB, with native's
residue at `2 x payload + 48` (one list header), the push-growth history
that is #203's separable second half. F-0104 closes with that
after-table. What stays open is the library's ability to spend it: wolf-lang#229
gave the language a byte type and no byte-typed builtin. `s.bytes()`,
`str_from_utf8` and all six `fs`/`net` byte builtins are still declared
over `List[int]`, and every one of std's sixteen byte-tier functions is a
thin wrapper over one of them, so a substituted signature would have to
convert elementwise against a builtin, and with a cumulative ledger the
intermediate stays charged: a substituted `fs.read_bytes` measures 17.0x
checked / 18.0x native, worse than the 16.0x it replaces, at every size,
at the io sites the ask was filed about. Nothing is worked around; the
sixteen signatures keep their form so the change stays a rename. Filed as
wolf-lang#231: move the eight builtin signatures and the substitution is
the rename it was designed to be.

Two findings and two closures. F-0106 is the producers gap above. F-0107
(wolf-lang#232): the checked machine charges 1,048,576, 16x the payload,
for a consumed `s.bytes()` walk that allocates nothing, where native and
lupin both charge 0. That is why the one substitution with a real native
win (`bytes.from_str` as a walk, 131,120 natively) regresses to 1,114,112
under `--checked`, and it makes a region cap mis-fire between tiers on
the idiom `std.bytes` teaches for byte walking. F-0105 closes: wolf-lang#220
landed in this span and its reproducer now reads `[83,84]` on all three
lanes, with the zero-width wolfc span gone. F-0103 is re-probed against a
moving compiler for the first time and is unmoved, and the probe got
sharper: the checked tier's `control flow in an argument` needs the row
consumed in the callee and not merely passed, so a callee that ignores
its row-typed parameter runs on every lane and reports a false heal.

Residues re-probed at the new pin: the chars-pairs tuple list refuses at
its eighth consecutive pin, F-0096 refuses verbatim, `List[int].in(r)`
is the `f062b17` string unchanged, and a `str` still charges no named
region's ledger on any tier.

## 2026-09-02 — the bytes get a width (`f062b17`)

lupin advances to v0.1.23 at conformance pin 8cda3aa (lupin 0.1.23, THE
LETTERS IN THE MIRROR), and its pin catches up to wolf's own: `1a5a7df`'s
35-commit gap, the largest this repo had recorded, closes to zero.
The wolf binary does not move (r06 takes it to v0.2.3), so for the
first time the three pins come apart on purpose. The data pin advances
to wolf-lang trunk 813153e, 19 commits ahead of both binaries,
suspending the one-sha invariant. That costs nothing, for a structural
reason: doctor never reads `vendor/upstream/PIN` (it gates the binary's
self-declared version and pin against `vendor/tools.toml`) and
`sync-pin` gates the snapshot against the submodule. Both were read out
of the gates' source before the run and confirmed by a green, silent
doctor. The 0.1.22 doctor pin retires. Drift was predicted at zero and
measured zero over 376x3, the third consecutive empty drift list, with
anchors 411 unmoved and `anchors.json` byte-identical across the span
(the re-vendor moved no bytes; F-0100's both-ways key-set diff was a
formality this time, and said so out loud).

The drift prediction's content was a number and a mechanism that
disagree. wolf-interp#55 puts trap-path stdout in lupin's records, so
the contract asked which std rows move. Eleven rows trap after printing,
grepped over all 56 trap files, read to confirm the print precedes the
trapping call, and checked against the ledger to confirm the lane runs
them (three more contain a `print(` that sits *after* the trap and never
executes). All eleven records changed shape and zero rows moved, because
this rig never looks at a trap's stdout in three independent places:
`classify`'s Trap arm discards the field by pattern, `diff_class`
compares `stdout_sha256` only under `Verdict::Exit(_)`, and lint R3 bars
`stdout=` beside a trap expectation outright. Measured on both sides of
the bump: at 0.1.22 lupin reported null where both wolf lanes already
carried `5726e3cf…`; at 0.1.23 it joins with the byte-identical digest.
The asymmetry was always lupin's alone, invisible because the comparator
does not look. #209's root-defer divergence heals with the same zero
effect (one executable `defer` in the tree, on no trapping path), and #56
is diagnostic wording, outside the diagnostic protocol.

wolf-lang#203's ask is filed as a spec-shaped proposal
(`#issuecomment-5509341730`), with the evidence and no std wrapper, since
`1a5a7df` measured that one changes no allocation. The io readers are measured
for the first time and reproduce the synthetic 16x to the byte, with one
sharp new result: `fs.read_chunk(f, n)` charges what the unbounded
`read_bytes` charges, so #203's preallocation property is *entirely*
untaken on the one surface that already knows its bound, a 2x sitting
unclaimed behind no new type at all. The proposal's spine is that there
is no width story to extend: the spec has no type inventory, no
`[type.int]`, no width vocabulary, no literal suffixes, and `int` carries
no defining clause anywhere. Both cheap answers fail by the same
mechanism, the std wrapper by measurement and the spec's own `distinct`
newtype by its own clause ("same layout as the base"), so the
recommendation is `[type.byte]` modelled on `[type.char]`, the spec's one
existing scalar-width clause, finishing the job wolf-lang `a900b8c` started when it
wrote "`char` is the scalar tier, never a byte". A stale count in F-0104
is corrected in passing: `std.bytes` has ten public functions and not
nine, all still monomorphic over `List[int]`.

F-0105 filed: wolfc's zero-width parse span (DIV-2026-020)
is reachable from ordinary std-side code, beyond the eight upstream
`grammar/` files. It turned up by accident while re-probing the `strbuf`
placement residue, and it confirms from a second independent rig why
nothing measured it (this runner compares codes, never spans). Recorded
on #220.

F-0103 re-measured verbatim and not adopted, since #201 has not ruled,
with the caveat that this bump's "unmoved" is cheap, because the wolf
binary did not move and the probe could not have. The checked tier's
`breach_is_a_row` flip is deferred: wolf-lang#221's item 1 has not merged (trunk
unmoved at 813153e and #219 still OPEN at both gauntlets), so the row
keeps its two-lane reason, with a lead left for wolf-lang#221 on the
`wolf run --checked` half of its bisection. Residues re-dated: the
chars-pairs tuple list refuses at its seventh consecutive pin, F-0096
verbatim, and the `str`-charges-no-region finding was re-probed instead
of carried, because the lupin binary moved, so the tier that could have
changed its answer is the one that got a new build; it still reads 0 on
all three lanes.

## 2026-09-02 — the budget has a shape (`1a5a7df`)

Pins advance to wolf v0.2.2 at 8cda3aa (THE LEARNERS' RELEASE) and
lupin v0.1.22 at conformance pin 2bfbe5e, both real tags, both
`--version`-bare. The span is 35 commits, the largest this repo has
crossed in one bump, and the gap between the two pins is named: a
windows native bring-up, an LSP navigation trio and four letters, none
of it lowering debt. Drift was predicted at zero and measured zero over
373x3, the second consecutive empty drift list, with anchors 404 -> 411
(+7: `mem.region.account{,.1,.2}` and `mem.region.cap{,.1,.2,.3}`) in the
first re-vendor to move bytes since `ec4241a`. The 0.1.20 doctor pin retires.

`std.mem.budget` lands. `charged(r)` and `live()` are the region ledger's
two queries (three lanes, including a `region` passed across a module
boundary; a `read` parameter retains an affine value, and that took a
probe to know), and `with_cap(n, f)` collapses the region containment join,
spawn, monitor, `select` and `is_alloc_contract()`, into one call whose
failure is the ordinary row `exhausted`. That is the shape lobo's
per-request 503 consumes. Fifteen probes ran before a line of the module
was written and five of them changed it (this list carried four of the
five until 2026-09-08, wolf-std#11 item 26; the findings register's `1a5a7df`
section, in the history at `d651cf92`, numbers all five). The first is the parenthesis
above — a `read` parameter retains an affine value, so `charged(r)` can be
a std function at all (p1/p14). The other four: a region may be taken and
never returned (native refuses `-> region`); the work's value cannot come back
at all (a channel in a std signature is refused on both wolf rungs); the
checked tier's C1 refusal is reached at execution and not statically (so
one function yields two different checked columns across three
witnesses); and the trap-shaped runner is not shipped because it is
`region r(cap: n)` with a library in the way. The row carries no payload
because `[mem.region.cap.3]`'s free-then-deliver teardown makes the dead
proc's charge unobservable by contract; a negative budget traps at the
door, so a caller's arithmetic mistake is answered with a trap and not
with a recoverable value.

wolf-lang#203's evidence is measured and written up (F-0104) instead of
built: a `List[int]` byte buffer charges 16x its payload on both wolf
tiers at every size from 1 KiB to 64 KiB, reproducing lobo's numbers to
the byte from a different program, and 32x under lupin, a multiplier the
issue does not carry. A fourth measurement rides along: a `str` charges
no named region's ledger on any tier, where `[mem.region.account.1]`
scopes that gap to the native one. The recommendation is a language
byte-width element type behind std's already-documented `Bytes`, because
every byte signature in std is monomorphic over `List[int]` today and
keeps its shape when it lands.

F-0103 re-measured verbatim and not adopted: wolf-lang#201 has not ruled,
and nothing in 35 commits touches `mem`'s argument handling, so
`bind, then name` stands. Residues re-dated: the chars-pairs tuple list
refuses at its sixth consecutive pin, F-0096 verbatim, and `strbuf.in(r)`
was re-probed for the first time instead of argued, because the span
moved regions, so the placement syntax was measured (absent on every
lane, `fail(E0201)` at parse for the struct form) instead of reasoned
from the commit list.

## 2026-09-01 — the row gets a name (`2d810dd`)

Pins advance to wolf v0.2.1 at 75fd2d0 (a real release tag again, so the
`3d24c59` dev stamp retires and `wolf --version` answers bare) and lupin
v0.1.20 at conformance pin b80d239, four commits behind the data pin
with the gap named: r04's four measured letters. Drift was predicted at
zero and measured zero over 372x3, the first sc bump whose drift list
came back empty, with anchors held at 404.

`std.x.tls.client` answers its first consumer's ask (wolf-std#3):
`named` coarsens the module's twenty-row vocabulary into one
payload-carrying tag whose payload is the refusing row's own name, so
a caller writes one handler arm instead of twenty and never forges a
dead `Client`; `row_name` is its marking face. The call-site spelling
is `bind, then name`, and the module header says why. Adopted at the
negative battery's three naming sites with byte-identical stdout on
all three lanes. F-0103 filed (wolf-lang#201): the checked tier
refuses a raising call passed straight into a row-typed parameter
where lupin and the native rung both run it, the long-unexplained
cause of three `std.option` ledger rows. The client's lane note now
states what a handshake costs at unoptimized tiers: seconds, not
milliseconds.

## 2026-08-31 — the slice comes home (`3d24c59`)

Pins advance to wolf b80d239 (the wolf-lang#186 and wolf-lang#194 merges; a dev-stamped
build whose `+dev.b80d239` identity carries the pin clause doctor
gates, since no release tag exists past v0.2.0 and the release-tag rule's answer is the
dev brand) and lupin v0.1.19 at conformance pin 83f83bb, one
merge behind the data pin with the gap named. Drift predicted two
movers and measured three, all lupin, all deeper: the `578f5b9` byte-tier
rows go three-lane (F-0102 paid as filed) and
`loopback_handshake`'s lupin lane runs the full TLS 1.3 handshake
inside the 50M step budget, where `578f5b9`'s "and the step budget" was an
inference the resolve refusal had shadowed, and the measurement
outvoted it. F-0101 closes the `299df32` arc: `bytes.slice` re-adopts
`b[from..to]` (the retreat commit reverses) and the one row the `299df32`
adoption moved holds `run` on every lane with the range spelling,
found, filed, fixed and re-adopted. Struct patterns adopted where the
struct is born: 14 patterns at 8 files, probe-proven compositions
first, ledger flat throughout. The chars-pairs tuple list refused at
its fourth consecutive pin; F-0096 verbatim; anchors 404
(+`gram.pat.struct`).

## 2026-08-31 — the client shakes the hand (`578f5b9`)

std.x.tls.client lands: a TLS 1.3 client over the library's proven
halves, two-phase begin/complete for the single-threaded reality,
CertificateVerify verifies (ed25519 + ecdsa-p256; `f52e208`'s
verify-nothing retires), the eleven-shape negative battery refuses with
the row named, and the loopback flagship shakes hands with a server half
built from the same primitives. std.net gains `read_bytes`/`write_bytes`
and the deadline pair, making F-0049's `timeout` tag reachable.
F-0102 filed (wolf-interp#52): the byte tier dark under lupin 0.1.18.

## 2026-08-30 — the library writes the new words (`299df32`)

Pins advance to wolf v0.2.0 and lupin 0.1.18, both bare release
builds, and doctor now gates wolf's provenance from `--version` itself,
so a binary naming no pin is a red. The four `divergent(…)` ledger rows
flip to `run` as 0.1.18's notes predicted. The c33/c39 surface
is adopted as well as measured: `str +` at 23 of 27 candidate sites,
tuple destructuring at 10 sites, comma-grouped binders, and list
slices in 12 loops at 9 sites, with one lend retreat filed instead of
papered over (F-0101, wolf-lang#184). `gram.lex.ident` returns to the
anchor registry; the ledger stays flat throughout.

## 2026-08-30 — the divergences re-measure (`ec4241a`)

Pins converge on wolf 0a5c1af and lupin 0.1.17; drift was predicted
zero/zero and measured zero/zero. Residue row 6 heals, with `str + str`
running on all three lanes, and #50 healed with the `b326f09` cursor
boundary unmoved. The divergent four (wolf-interp#47/#48) stayed
unhealed at their third measurement, commented in place. Anchors +5,
clean; adoption candidates filed for the next contract and left
untaken.

## 2026-08-29 — the native lane comes home (`ae4234f`)

wolf at c1ca543 (the wolf-lang `7a77edd` apple wave plus wolf-lang `e561c6f` to wolf-lang `63454f6`) un-parks the
staticlib: all three lanes light on macOS/arm64, with 364 of 365 rows
confirming the linux record silently, one wolf-lang `30824b7` healing, and zero
divergences. Native x/ rows run in ≤1.4 s against the 60 s ceiling.
F-0096 re-measured unhealed; F-0100 filed (wolf-lang#170, the
spec-extract anchor loss).

## 2026-08-28 — the waivers die (`54764c1`)

lupin 0.1.15 brings both binaries and the data pin to one sha: three
waivers dead and three lupin ledger columns flip to `run`.
std.unicode is retyped on `char` per `[type.char]`: `from_code -> char !
{none}`, the predicates compare char literals, `code`/`from_code` are
the only int doors, and `code_points` stays int. The four
divergent rows re-measured unhealed; the `slow` word retires on the
arm64 rig's own refusal.

## 2026-08-28 — the twenty-eight re-measured (`6550ed6`)

F-0018's 28 boundary-blocked contracts, re-tested clause by clause
across two wolf acquisitions: 24 of 28 shipped, including three new
this change on the `char` surface (`str.to_list_chars`,
`strbuf.push(char)`, `unicode.code(char)`), with a four-item residue
listed and owned. `^n` healed; F-0096–F-0099 filed; the `divergent(…)`
ledger word is born for rows whose wrongness is the counterparty's.
35 rows deeper, 25 honest-downs. Pins a900b8c + lupin 0.1.14.

## The TLS rungs — `a3798b1` → `c8c0c28` (2026-08-27)

- `c8c0c28` — ECDSA-P256 as evidence: RFC 6979, Wycheproof
  secp256r1 (484 vectors) and CAVP 186-4 SigVer/SigGen vendored, every
  vector reproduced by a from-scratch big-int reference first; the
  emitters are native-only, since a P-256 verify is two table-free
  ladders, past the checked and lupin step budgets. The data-pin bump
  moved zero ledger rows.
- `b326f09` — the certificate: an X.690 DER decoder, RFC 5280 X.509
  profile, and Ed25519 chain validation over an in-repo test PKI; 25
  malformed inputs reject with the reason named, and an unsupported
  algorithm is named and never accepted. F-0079 found fixed upstream
  (lupin 0.1.13)
  and closed.
- `f52e208` — the handshake: message flow, transcript hash, the X25519
  key schedule, Finished, and the client state machine, RFC 8448-gated
  on all three lanes. The wolf-wws seam freezes.
- `a3798b1` — the record layer: HKDF-Expand-Label, per-record nonce,
  TLSCiphertext seal/open over ChaCha20-Poly1305, RFC 8448-gated,
  three-lane. F-0094 and F-0095 (wolf-lang#139) filed.

## The crypto ladder — `1d7f630` → `288ce81` (2026-08-26/27)

- `288ce81` — the ACME signature: JWS/EdDSA compact and flattened, OKP
  JWK with the RFC 7638 thumbprint, and the ACME request body
  (RFC 7515/8037/7638/8555), byte-exact against the RFC vectors; the
  wolf-wws seam freezes. The native/wolfc rows are the environment
  crypto-drift class; lupin green, CI-gated.
- `22c9021` — the curve and the signature: X25519 and Ed25519 from
  RFC 7748/8032 over a checked-int field, 669 Wycheproof vectors with
  every flag decided; the dark lane lights, 41 rows. Typed-int limb
  discipline kills the i32-literal default.
- `9f8f042` — the cipher that needs no tables: ChaCha20-Poly1305 from
  RFC 8439, 353 vectors green; the tag compare marked for the
  constant-time tier.
- `1d7f630` — the digest ladder: SHA-2, HMAC and HKDF written from the
  documents, 1210 vectors green; the `slow` ledger word is born for a
  lane whose semantics are right and whose clock is too slow.

## The text and json turn — `7175949` → `e2c5719` (2026-08-13 → 08-26)

- `e2c5719` — the DOM half: std.json gains a checked handle over the
  declared json kernels, rows verbatim.
- `1448604` (2026-08-24) — each word, without the list: `each_word` as
  the lazy walk and `words_count` as the counting fold.
- `aad9939` (2026-08-21) — the callable core, std's first higher-order
  tier: list predicates and relations as `fn` values; both F-0052
  wildcard handlers retire (the arms discriminate at lupin 0.1.13),
  the json F-0079 split retires and its witness catches the sequel
  (F-0084); F-0082–F-0086 filed from the change's probes.
- `1448604` (2026-08-14) — the four owed contracts, all paid:
  `json.parse`, `json.unescape`, `escape`'s totality, and
  `hex.decode_str`.
- `aad9939` (2026-08-13) — the json DOM, and a way back from bytes:
  `bytes.to_str` lands on wolf-lang `e794ea7`'s `str_from_utf8` (F-0057 closed after
  four changes of refusing an ASCII-only border post).
- `7175949` (2026-08-13) — eight functions walk the wolf-lang#80 byte view
  instead of copying.

(The ids `aad9939` and `1448604` were each used twice in the track's history;
the entries above are ordered by landing date.)

## The os surface — `1750278` → `f1f7c5a` (2026-08-11/12)

- `f1f7c5a` — std.process: the pure builder over the process trio
  (`start` and `slot`, because spawn and handle were keywords,
  F-0062), the checked lane recorded as measured; the signal row joins
  the taxonomy;
  `io.input_all` and `net.read_all` rewritten on the now-legal
  re-raising loop; seven ledger rows flip on the wolf-lang `3d5cee6` and wolf-lang `26fa98e` rulings.
- `b1a0473` — std.time (instant and duration facades, exact RFC 3339
  render, the Clock tag), std.env (argv arrives in std), and
  std.x.json, the nursery's first tenant, with its banner and
  three-outcome graduation clock.
- `d132ce6` — the F-0018 prize spent: std.str grows 16 → 37 functions,
  std.bytes is born at 9, twenty census rows flip, and the first
  all-three-lane test block lands.
- `6338fec` — std.net: ten functions and two types over the wolf-lang `dae8ea0`
  builtins, the row vocabulary verbatim, take-consumed close;
  `read_all` written then withdrawn on the change's headline finding
  (F-0052, filed).
- `1750278` — std.fs (15 functions plus File with take-consumed close)
  and std.io (the write family, `input_line`, `prompt`); `copy`
  renamed `copy_file` (reserved keyword), `read_line` renamed
  `input_line` (prelude shadowing recursed under lupin); ten blocked
  contracts, filed.

## The core library — `39b2b37` → `da3fe1b` (2026-08-10/11)

- `da3fe1b` — std.option lands, six functions executing under lupin;
  errors at five and testing at thirteen with static-contract freight
  stated per function; the lowercase-tag rename (148 occurrences,
  zero ledger movement).
- `77bb253` — fmt and encoding: exact float formatting (half-even
  fixed and exp, genuinely shortest `to_str`, correctly rounded
  `parse_float`), hex and base64 over a documented 0..255 byte
  contract, json escaping with 22 bodies; `hex.encode(str)` stated
  impossible and left unbuilt.
- `49ac20a` — math, sort, search: 71 of 74 contracts with bodies;
  pure-wolf transcendentals at measured ulp 1 (3 for `powf`); the
  pcg32 stream pinned and cross-checked.
- `7e8dc2a` — strings and bytes: str 18 via the one safe primitive,
  strbuf 8, unicode 9 with the 25-entry case table pinned per code
  point; ascii-only find/split refused on principle; 28 contracts
  blocked on the missing boundary primitive (F-0018, the track's
  central filing).
- `3762a3c` — collections: std.list 19 executing, std.map 13, pool
  reserve/init; set and deque generics held as reviewed contracts
  blocked on `struct[T]`.
- `39b2b37` — cmp complete (Ordering with IEEE total order, Eq/Ord,
  min/max/clamp), testing five, iter prototypes; option blocked on
  row-position parsing, filed.

## 2026-08-10 — the rig (`e39f8cf`)

The track opens: pins to the wolf-lang data snapshot and both
implementation binaries, an xtask `std-test` runner staging every
module through both implementations' `conform-run` with record
validation and bidirectional ledger enforcement, `doctor`,
`sync-pin`, the findings register (F-0001 on day one), and the
prelude proof module (`least`, `greatest`, `magnitude`) green under
both implementations with identical stdout hashes.

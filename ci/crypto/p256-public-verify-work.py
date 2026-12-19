"""Count executed work, not elapsed time, for public P-256 verification.

p256-public.json quotes Wycheproof ecdsa_secp256r1_sha256_test tcIds,
the three valid CAVP SigVer cases in cavp_sigver_p256.lu (in order, DER
encoded), vendor/vectors/pki/ecdsa.hex and RFC 8448 section 6. Changed
messages append '!' except for the RFC case, which flips the last bit
of the transcript hash. cv-refusal pairs the certificate signature with
unrelated TLS content. 'columns' counts nonzero public bit pairs and
'units' bounds the per-call ledger, both measured before sharing doubles.
"""
import json
from pathlib import Path
import re

CASES = json.loads(Path(__file__).with_name('p256-public.json').read_text(encoding='utf-8'))
COUNTERS = {'pt_add': 'adds', 'pt_double': 'doubles', 'pt_select': 'selects', 'fe_mul': 'products'}
SAFETY = '// # Safety: only this single-threaded test accesses the counters.'


# Public test scalars 1 and n-1 give G and -G. The uncompressed points
# are also the public keys in Wycheproof tcIds 444 and 446 respectively.
GX = '046b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296'
KEYS = (
    ('key-one', '00' * 31 + '01', GX + '4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5'),
    ('key-n-minus-one', 'ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632550',
     GX + 'b01cbd1c01e58065711814b583f061e9d431cca994cea1313449bf97c840ae0a'),
)


def check_callers(text):
    # Count all references, including any use as a function value. Require
    # one private definition and one direct call inside the public verifier.
    code = re.sub(r'//[^\n]*', '', text)
    verify = re.search(r'^pub fn verify\(.*?^\}', code, re.M | re.S)
    if (not verify or not re.search(r'^fn verify_joint\(', code, re.M)
            or len(re.findall(r'\bverify_joint\b', code)) != 2
            or not re.search(r'\bverify_joint\s*\(', verify[0])):
        raise ValueError('p256-joint-callers: expected only verify to call verify_joint')


def source(root):
    # Copy only the two reachable closures. Never patch std or instrument
    # the stock calls, which run in the same executable.
    text = (root / 'std/x/crypto/p256/p256.lu').read_text(encoding='utf-8')
    text = re.sub(r'//[^\n]*', '', text)
    functions = {m[1]: m[0] for m in re.finditer(r'^(?:pub )?fn (\w+)\(.*?^\}', text, re.M | re.S)}
    todo = ['verify_der', 'public_key']
    seen = set()
    parts = ['use std.hex', 'use std.x.crypto.sha2', 'use std.x.crypto.p256']
    parts.extend(f'var {v}: int = 0' for v in COUNTERS.values())
    parts.extend(re.findall(r'^struct (?:Fe|Pt|PtOpt|DerInt|SigOpt) \{.*?^\}', text, re.M | re.S))
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        body = functions[name].removeprefix('pub ')
        todo.extend(c for c in re.findall(r'(?<![.\w])(\w+)\s*\(', body) if c in functions)
        if name in COUNTERS:
            v = COUNTERS[name]
            body = body.replace('{', f'{{\n    {SAFETY}\n    unsafe {{ {v} = {v} + 1 }}', 1)
        parts.append(body)
    if not {'verify', 'fe_mul', 'pt_add', 'pt_double'} <= seen:
        raise ValueError('incomplete public verification probe')
    parts.append('''
fn b(s: str) -> List[byte] { hex.decode(s) else List[byte]() }

fn one(id: str, key: List[byte], msg: List[byte], sig: List[byte]) {
    let stock = region(cap: 2097152)
    let probe = region(cap: 2097152)
    var a = false
    var bval = false
    in stock {
        a = p256.verify_der(key, msg, sig)
    }
    // # Safety: only this single-threaded test accesses the counters.
    unsafe {
        adds = 0
        doubles = 0
        selects = 0
        products = 0
    }
    in probe {
        bval = verify_der(key, msg, sig)
    }
    let u = region_bytes(stock)
    let v = region_bytes(probe)
    // # Safety: only this single-threaded test accesses the counters.
    unsafe {
        print("{id} {a} {bval} {u} {v} {adds} {doubles} {selects} {products}")
    }
}

fn schedule(id: str, d: List[byte], expected: List[byte]) {
    let stock = bytes_eq(p256.public_key(d), expected)
    // # Safety: only this single-threaded test accesses the counters.
    unsafe {
        adds = 0
        doubles = 0
        selects = 0
    }
    let actual = public_key(d)
    let probe = bytes_eq(actual, expected)
    // # Safety: only this single-threaded test accesses the counters.
    unsafe {
        print("{id} {stock} {probe} {adds} {doubles} {selects}")
    }
}

fn main() {''')
    for case in CASES:
        if not re.fullmatch('[a-z0-9-]+', case['id']) or not all(
                re.fullmatch('(?:[0-9a-f]{2})*', case[k]) for k in ('key', 'message', 'signature')):
            raise ValueError('malformed public verification fixture')
        parts.append('    one("{id}", b("{key}"), b("{message}"), b("{signature}"))'.format(**case))
    for name, scalar, expected in KEYS:
        parts.append(f'    schedule("{name}", b("{scalar}"), b("{expected}"))')
    return '\n'.join(parts) + '\n}\n'


def check(text):
    rows = text.splitlines()
    for name, _, _ in reversed(KEYS):
        row = rows.pop() if rows else ''
        if row != f'{name} true true 256 256 256':
            raise ValueError(('p256-key-schedule', name, row))
    if len(rows) != 25 or len({c['id'] for c in CASES}) != 25 or len(CASES) != 25:
        raise ValueError('expected 25 distinct public verification cases')
    failures = []
    for row, case in zip(rows, CASES):
        name, stock, probe, u, v, *work = row.split()
        valid = str(case['valid']).lower()
        if name != case['id'] or stock != valid or probe != valid or u != v or not 0 < int(u) <= case['units']:
            raise ValueError(('public verification verdict or allocation', case['id'], row))
        # One G+Q, then one addition for each occupied column. A double
        # costs 13 products, an add 14; 388 products lie outside the sum.
        adds = 1 + case['columns']
        expected = [adds, 256, 0, 388 + 256 * 13 + adds * 14]
        if not 1 <= adds <= 257 or list(map(int, work)) != expected:
            failures.append((row, expected))
    if failures:
        raise ValueError(('p256-public-verify-work', failures))

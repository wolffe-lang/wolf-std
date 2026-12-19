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


def source(root):
    # Copy just the local functions reachable from verify_der. Never patch
    # std or instrument the stock call, which runs in the same executable.
    text = (root / 'std/x/crypto/p256/p256.lu').read_text(encoding='utf-8')
    text = re.sub(r'//[^\n]*', '', text)
    functions = {m[1]: m[0] for m in re.finditer(r'^(?:pub )?fn (\w+)\(.*?^\}', text, re.M | re.S)}
    todo = ['verify_der']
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

fn main() {''')
    for case in CASES:
        if not re.fullmatch('[a-z0-9-]+', case['id']) or not all(
                re.fullmatch('(?:[0-9a-f]{2})*', case[k]) for k in ('key', 'message', 'signature')):
            raise ValueError('malformed public verification fixture')
        parts.append('    one("{id}", b("{key}"), b("{message}"), b("{signature}"))'.format(**case))
    return '\n'.join(parts) + '\n}\n'


def check(text):
    rows = text.splitlines()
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

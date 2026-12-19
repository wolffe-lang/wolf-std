"""Count public P-256 verification work and check two fixed schedules.

The public_key and sign roots compare a test-only instrumented copy with
stock and known answers. The public scalars 1, n-1 and the RFC 6979 A.2.5
example and its signature on "sample" each require one full ladder. These
counts are not a certificate of machine-level constant-time behavior.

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


# RFC 6979 A.2.5, P-256 and SHA-256. This test vector is public.
RFC_SCALAR = 'C9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721'
RFC_POINT = ('04' + '60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6'
             '7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299')
RFC_SAMPLE = ('EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716'
              'F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8')

# Public test scalars 1 and n-1 give G and -G. The uncompressed points
# are also the public keys in Wycheproof tcIds 444 and 446 respectively.
GX = '046b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296'
KEYS = (
    ('key-one', '00' * 31 + '01', GX + '4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5'),
    ('key-n-minus-one', 'ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632550',
     GX + 'b01cbd1c01e58065711814b583f061e9d431cca994cea1313449bf97c840ae0a'),
    ('key-rfc6979', RFC_SCALAR, RFC_POINT),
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


def check_module(directory):
    # Wolf private functions are visible to sibling files in this directory.
    files = sorted(directory.glob('*.lu'))
    check_callers('\n'.join(path.read_text(encoding='utf-8') for path in files))


def source(root):
    # Copy only the three reachable closures. Never patch std or instrument
    # the stock calls, which run in the same executable.
    text = (root / 'std/x/crypto/p256/p256.lu').read_text(encoding='utf-8')
    text = re.sub(r'//[^\n]*', '', text)
    functions = {m[1]: m[0] for m in re.finditer(r'^(?:pub )?fn (\w+)\(.*?^\}', text, re.M | re.S)}
    todo = ['verify_der', 'public_key', 'sign']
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
        if name == 'public_key':
            # Negative control in the extracted test copy only. Keep the
            # mixed RFC case intact. Pin both altered inputs to published
            # constants and never send a caller-supplied scalar to the scan.
            original = '    let q = scalar_mul(d, pt_base())'
            if body.count(original) != 1:
                raise ValueError('expected one extracted point product')
            replacement = f"""    var q = pt_identity()
    let one = b("{KEYS[0][1]}")
    let last = b("{KEYS[1][1]}")
    let zero = b("{'00' * 32}")
    if bytes_eq(d, one) {{
        q = verify_joint(one, zero, pt_base())
    }} else if bytes_eq(d, last) {{
        q = verify_joint(last, zero, pt_base())
    }} else {{
        q = scalar_mul(d, pt_base())
    }}"""
            body = body.replace(original, replacement)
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

fn schedule(id: str, d: List[byte], expected: List[byte], signing: bool) {
    var stock = false
    if signing {
        stock = bytes_eq(p256.sign(d, "sample".bytes()), expected)
    } else {
        stock = bytes_eq(p256.public_key(d), expected)
    }
    // # Safety: only this single-threaded test accesses the counters.
    unsafe {
        adds = 0
        doubles = 0
        selects = 0
    }
    var probe = false
    if signing {
        probe = bytes_eq(sign(d, "sample".bytes()), expected)
    } else {
        probe = bytes_eq(public_key(d), expected)
    }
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
        parts.append(f'    schedule("{name}", b("{scalar}"), b("{expected}"), false)')
    parts.append(f'    schedule("sign-sample", b("{RFC_SCALAR}"), b("{RFC_SAMPLE}"), true)')
    return '\n'.join(parts) + '\n}\n'


def check(text):
    rows = text.splitlines()
    schedules = ['key-one', 'key-n-minus-one', 'key-rfc6979', 'sign-sample']
    expected_rows = [f'{name} true true 256 256 256' for name in schedules]
    if rows[25:] != expected_rows:
        raise ValueError(('p256-key-schedule', rows[25:], expected_rows))
    rows = rows[:25]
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

"""Refresh fixed RFC 4648 vectors using Python's base64 as a black box."""
import base64
import os
import subprocess
from pathlib import Path
import sys

path = Path(__file__).with_name('python_oracle.lu')
lines = ['//! check: run(exit=0)', '//! phase: run', '//! conforms: std.base64', '//!', '//! Fixed vectors from Python base64; regenerate with generate_oracle.py.', '', 'use std.base64', '', 'fn same(a: List[byte], b: List[byte]) -> bool {', '    if a.len != b.len { return false }', '    for i in 0..a.len {', '        if a[i] != b[i] { return false }', '    }', '    true', '}', '', 'fn main() -> !int {', '    let empty = List[byte]()']
for index, n in enumerate([0,1,2,3,4,5,6,7,8,63,64,65,255,256,257,258]):
    data = bytes((i * 73 + 19) % 256 for i in range(n))
    std = base64.b64encode(data).decode('ascii')
    url = base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')
    lines.extend(['    {', '        var input = List[byte]()', f'        for i in 0..{n} {{ (mut input).push(((i * 73 + 19) % 256) as byte) }}', f'        if base64.encode(input) != "{std}" {{ return {index*4+1} }}', f'        if base64.url_encode(input) != "{url}" {{ return {index*4+2} }}', f'        if same(base64.decode("{std}") else copy empty, input) == false {{ return {index*4+3} }}', f'        if same(base64.url_decode("{url}") else copy empty, input) == false {{ return {index*4+4} }}', '    }'])
lines.extend(['    0', '}', ''])
expected = subprocess.run(
    [os.environ['WOLF_BIN'], 'fmt', '-'], input='\n'.join(lines),
    text=True, capture_output=True, check=True,
).stdout
if '--check' in sys.argv:
    if path.read_text() != expected:
        raise SystemExit('base64 Python oracle vectors are stale')
else:
    path.write_text(expected)

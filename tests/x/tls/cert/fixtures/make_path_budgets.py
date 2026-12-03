#!/usr/bin/env python3
"""Own RFC 5280/8410 fixture construction; OpenSSL CLI signs, no library source.
The deterministic seeds are public test data, never production credentials.
"""
import argparse, hashlib, json, os, pathlib, subprocess
P=argparse.ArgumentParser(); P.add_argument('output', type=pathlib.Path); P.add_argument('--openssl', required=True); a=P.parse_args()
r=a.output; r.mkdir(parents=True, exist_ok=False)
env={'PATH':'/usr/bin:/bin', 'HOME':str(r), 'SHELL':'/bin/sh', 'OPENSSL_CONF':str(r/'empty.cnf')}; (r/'empty.cnf').write_text('')
def run(args):
 p=subprocess.run([a.openssl,*map(str,args)],cwd=r,env=env,capture_output=True,timeout=30)
 if p.returncode: raise RuntimeError(p.stderr.decode())
 return p.stdout

def tlv(tag,v):
 n=len(v); b=n.to_bytes(max(1,(n.bit_length()+7)//8),'big'); return bytes([tag])+(bytes([n]) if n<128 else bytes([128+len(b)])+b)+v
def seq(*xs):return tlv(0x30,b''.join(xs))
def integer(n):
 b=n.to_bytes(max(1,(n.bit_length()+7)//8),'big'); return tlv(2,(b'\0' if b[0]&128 else b'')+b)
def oid(h):return tlv(6,bytes.fromhex(h))
def name(s):return seq(tlv(0x31,seq(oid('550403'),tlv(12,s.encode()))))
alg=seq(oid('2b6570'))
keys={}
for k in ('root','old','new','other','unsupported-key'):
 seed=hashlib.sha512(('public certificate path fixture '+k).encode()).digest()[:57 if k=='unsupported-key' else 32]
 keyalg=seq(oid('2b6571')) if k=='unsupported-key' else alg
 key=r/(k+'.key');key.write_bytes(seq(integer(0),keyalg,tlv(4,tlv(4,seed))));key.chmod(0o600)
 pub=run(['pkey','-inform','DER','-in',key,'-pubout','-outform','DER']); keys[k]=(key,pub)
def ext(o,v,critical=False):return seq(oid(o),*( [tlv(1,b'\xff')] if critical else []),tlv(4,v))
serial=0; certs={}; meta={}
def cert(label,subject,issuer,key='old',signer='root',ca=True,pathlen=None,start='210101000000Z',end='400101000000Z',extensions=(),padding=0,sigalg=None,usage=None):
 global serial
 serial+=1
 bc=seq(*( [tlv(1,b'\xff')] if ca else []),*( [integer(pathlen)] if pathlen is not None else []))
 ex=[ext('551d13',bc,True),ext('551d0f',tlv(3,usage if usage is not None else (b'\x01\x06' if ca else b'\x07\x80')),True)]
 if not ca:ex += [ext('551d25',seq(oid('2b06010505070301'))),ext('551d11',seq(tlv(0x82,b'path.test')))]
 ex+=extensions
 if padding:ex+=[ext('2b0601040183b20301',bytes(padding))]
 algorithm=alg if sigalg is None else sigalg
 tbs=seq(tlv(0xa0,integer(2)),integer(serial),algorithm,name(issuer),seq(tlv(0x17,start.encode()),tlv(0x17,end.encode())),name(subject),keys[key][1],tlv(0xa3,seq(*ex)))
 (r/'tbs.bin').write_bytes(tbs)
 signature=run(['pkeyutl','-sign','-rawin','-keyform','DER','-inkey',keys[signer][0],'-in',r/'tbs.bin'])
 der=seq(tbs,algorithm,tlv(3,b'\0'+signature));certs[label]=der
 meta[label]={'subject':subject,'issuer':issuer,'key':key,'signer':signer,'ca':ca,'pathlen':pathlen,'bytes':len(der),'sha256':hashlib.sha256(der).hexdigest()}
 return der
cert('root','R','R','root','root');cert('wrong','R','R','other','other');cert('unrelated','U','U','root','root');cert('leaf','L','R',ca=False)
cert('bad-signature','L','R',signer='other',ca=False)
cert('expired','R','R','root','root',end='220101000000Z')
cert('nonca','R','R','root','root',ca=False)
cert('unsupported','R','R','unsupported-key','root')
cert('nc-root','R','R','root','root',extensions=[ext('551d1e',seq(),True)])
cert('nc-leaf','L','R',ca=False,extensions=[ext('551d1e',seq(),True)])
cert('critical-leaf','L','R',ca=False,extensions=[ext('2b0601040183b20302',b'\0',True)])
cert('expired-leaf','L','R',ca=False,end='220101000000Z')
cert('future-leaf','L','R',ca=False,start='390101000000Z')
cert('usage-leaf','L','R',ca=False,usage=b'\x01\x06')
# Unique non-self-issued chain: leaf + fifteen/sixteen intermediates.
for count in (8,15,16):
 for i in range(count): cert(f'depth{count}-i{i}',f'D{count}-{i}', 'R' if i==0 else f'D{count}-{i-1}',signer='root' if i==0 else 'old')
 cert(f'depth{count}-leaf','L',f'D{count}-{count-1}',signer='old',ca=False)
# Deep branch then shallow wrapper. The I wrappers share subject and key.
cert('branch-leaf','L','I',signer='old',ca=False)
cert('i-deep','I','J',signer='old');cert('j','J','K',signer='old');cert('k','K','R');cert('i-short','I','R')
# Same complete DER B revisited after a pathLen-sensitive failed branch.
cert('revisit-root','R','R','root','root',pathlen=2)
cert('revisit-i-deep','I','D',signer='old');cert('d','D','B',signer='old');cert('b','B','R');cert('revisit-i-short','I','B',signer='old')
# Self-issued peer duplicated under another occurrence, plus alternate path.
cert('loop-leaf','L','A',signer='old',ca=False);cert('a-loop','A','A',signer='old');cert('a-short','A','R')
# Cross-signed CA wrapper routes to root and can itself be a supplied anchor.
cert('cross-leaf','L','X',signer='old',ca=False);cert('cross','X','R')
# Noncritical identifiers cannot override Name + real signature.
ski=ext('551d0e',tlv(4,b'\x11'*20));aki=ext('551d23',seq(tlv(0x80,b'\x22'*20)))
cert('hint-root','R','R','root','root',extensions=[ski]);cert('hint-leaf','L','R',ca=False,extensions=[aki])
cert('hint-wrong','L','R',signer='other',ca=False,extensions=[ext('551d23',seq(tlv(0x80,b'\x11'*20)))])
# Rollover is self-issued by Name, not self-signed: new key signed by old.
cert('old-ca','A','R','old','root',pathlen=0);cert('rollover','A','A','new','old');cert('roll-leaf','L','A','other','new',ca=False)
cert('nonself-rollover','B','A','new','old');cert('nonself-leaf','L','B','other','new',ca=False)
# Valid, signed certificates with an opaque noncritical padding extension.
# Find exact default-byte witnesses despite DER long-form length transitions.
for label,target,ca in [('chain-1m',1048576,False),('chain-1m-plus',1048577,False),('roots-2m',2097152,True),('roots-2m-plus',2097153,True)]:
 pad=target-400
 while True:
  data=cert(label,'R' if ca else 'L','R','root' if ca else 'old','root',ca=ca,padding=pad)
  diff=target-len(data)
  if not diff:break
  pad+=diff
# CA targets still need leaf usage/SAN checks, but never count as an
# intermediate beneath their prospective issuer. An identical CA anchor
# is a separate terminating input, not an on-path peer continuation.
ca_san=[ext('551d11',seq(tlv(0x82,b'path.test')))]
cert('target-ca','T','A','new','old',ca=True,usage=b'\x01\x86',extensions=ca_san)
cert('target-root-ca','R','R','root','root',ca=True,pathlen=0,usage=b'\x01\x86',extensions=ca_san)
# The root-byte cap applies to the complete list, not to one certificate.
# Partition its2MiB at-limit witness into signed1MiB CA occurrences.
pad=1048576-400
while True:
 data=cert('root-1m','R','R','root','root',ca=True,padding=pad)
 diff=1048576-len(data)
 if not diff:break
 pad+=diff
# Small differential root-byte witness; the full2MiB list remains a
# separate native/checked qualification fixture, not a slow skip.
for label,target in [('root-16k',16384),('root-16k-plus',16385)]:
 pad=target-400
 while True:
  data=cert(label,'R','R','root','root',ca=True,padding=pad)
  diff=target-len(data)
  if not diff:break
  pad+=diff
for label,data in certs.items():(r/(label+'.der')).write_bytes(data)
partitioned=certs['root-1m']*2
(r/'roots-2m-parts.bin').write_bytes(partitioned)
lists={'roots-2m-parts.bin':{'bytes':len(partitioned),'sha256':hashlib.sha256(partitioned).hexdigest(),'occurrences':['root-1m','root-1m']}}
(r/'manifest.json').write_text(json.dumps({'recipe':'Own RFC 5280/8410 DER, deterministic public Ed25519 test seeds; OpenSSL pkeyutl signing only','openssl':run(['version']).decode().strip(),'certificates':meta,'lists':lists},indent=2,sort_keys=True)+'\n')
for p in r.glob('*.key'):p.unlink()
(r/'tbs.bin').unlink();(r/'empty.cnf').unlink()

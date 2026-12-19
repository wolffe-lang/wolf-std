"""Export the macOS TLS interpreter only after checking the selected binary."""
import os
import platform
import ssl
import sys


def publish(env, *, path, version, host, machine, tls):
    flags = {name: getattr(tls, name, False) for name in ('HAS_TLSv1_3', 'HAS_TLSv1_2', 'HAS_ALPN')}
    print('TLS-PYTHON', '.'.join(map(str, version)), host, machine, tls.OPENSSL_VERSION,
          *(f'{name}={value}' for name, value in flags.items()), f'executable={sys.executable}')
    if (not os.path.isabs(path) or '\n' in path or '\r' in path
            or not os.path.samefile(path, sys.executable)):
        raise ValueError('setup-python did not select this executable')
    if (version, host, machine) != ((3, 15, 3), 'darwin', 'arm64'):
        raise ValueError('expected Python 3.15.3 on macOS arm64')
    if not tls.OPENSSL_VERSION.startswith('OpenSSL '):
        raise ValueError('expected Python linked against OpenSSL')
    missing = [name for name, present in flags.items() if not present]
    if missing:
        raise ValueError('missing TLS capabilities: ' + ', '.join(missing))
    # Both xtasks honor PYTHON. Do not change PATH for unrelated tools.
    env.write(f'PYTHON={path}\n')


if __name__ == '__main__':
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf-8') as output:
        publish(output, path=os.environ['TLS_PYTHON'], version=sys.version_info[:3],
                host=sys.platform, machine=platform.machine(), tls=ssl)

"""Rebuild the embedded runtime offline from local ZIPs without running them."""
import argparse
import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'tools' / 'runtime.sha256'


def members(source):
    with ZipFile(source) as z:
        if 'GettyBatch-1.0.exe' in z.namelist():
            exe = z.getinfo('GettyBatch-1.0.exe')
            if exe.file_size > 100_000_000:
                raise ValueError('Unexpected application size')
            with ZipFile(io.BytesIO(z.read(exe))) as inner:
                yield inner
        else:
            yield z


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path, nargs='+', help='Release ZIP or local embeddable Python ZIP and Windows wheels')
    options = parser.parse_args()
    dest = ROOT / 'runtime.zip'
    if dest.exists():
        parser.error('runtime.zip exists. Use a fresh checkout.')
    wanted = {}
    for line in INDEX.read_text(encoding='utf8').splitlines():
        digest, name = line.split('  ', 1)
        wanted[name] = digest
    with TemporaryDirectory(dir=ROOT) as d:
        tmp = Path(d) / 'runtime.zip'
        with ZipFile(tmp,'w',compression=ZIP_DEFLATED,compresslevel=6) as out:
            for source in options.archives:
                for z in members(source):
                    for entry in z.infolist():
                        key = entry.filename
                        if key not in wanted:
                            continue
                        if entry.file_size > 100_000_000:
                            raise ValueError('Unexpected entry size: '+key)
                        data = z.read(entry)
                        if hashlib.sha256(data).hexdigest() != wanted[key]:
                            raise ValueError('Unexpected dependency content: '+key)
                        out.writestr(key, data)
                        del wanted[key]
        if wanted:
            raise ValueError('Missing dependencies: '+', '.join(sorted(wanted)[:6]))
        tmp.rename(dest)
    print('Verified runtime:', dest)


if __name__ == '__main__':
    main()

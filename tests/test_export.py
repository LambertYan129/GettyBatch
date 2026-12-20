import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np,app
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
with TemporaryDirectory() as d:
    out=Path(d)
    class Clock:
        @staticmethod
        def now():return datetime(2000,1,1,10,28,35)
    app.datetime=Clock
    def export(n):
        with app.open_report(out) as f:
            f.write(str(n))
        tmp=app.staging_file(out)
        tmp.write_bytes(str(n).encode())
        return app.publish(tmp,out,'测试','.png')
    original=out/'测试.png'
    original.write_bytes(b'original')
    with ThreadPoolExecutor(max_workers=4) as pool:
        names=list(pool.map(export,range(8)))
    assert len(set(names))==8 and original.read_bytes()==b'original'
    assert sorted(p.name for p in (out/'log').iterdir())==['20000101_102835.csv']+[f'20000101_102835_{j}.csv' for j in range(2,9)]
    assert app.stem_for(Path('测试.JPG.jpg.png'))=='测试'
    z=np.zeros((80,80,3),np.uint8);a=z.copy();a[0]=1
    try:app.save_verified(out,'broken',z,a,None,None,[(3,4,5,9)])
    except ValueError as e:assert '框外' in str(e)
    else:raise ValueError('Invalid result published')
    assert not (out/'broken.png').exists() and not list(out.rglob('*.part'))
    print('Concurrent exports / timestamp collisions / verified failure cleanup passed')

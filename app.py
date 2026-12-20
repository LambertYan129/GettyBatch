"""GettyBatch 1.0 | 离线参考图辅助修复"""
from pathlib import Path
from datetime import datetime
import csv,sys,argparse,os,tempfile
from itertools import count
import cv2
import numpy as np
from PIL import Image,ImageDraw
import pairing as P
from restore import restore
from legacy import EXT

ROOT=Path(os.environ.get('GETTY_DIR',Path(__file__).resolve().parent))
cv2.setNumThreads(2)
if sys.stdout and hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(errors='replace')

def open_report(folder):
    log=folder/'log'
    log.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    for path in candidates(log,stamp,'.csv'):
        try:
            return path.open('x',encoding='utf-8-sig',newline='')
        except FileExistsError:
            continue

def candidates(folder,stem,ext):
    yield folder/(stem+ext)
    for index in count(2):
        yield folder/(stem+'_'+str(index)+ext)

def publish(tmp,out,stem,ext):
    # Windows rename fails atomically when another running export got there first.
    for dest in candidates(out,stem,ext):
        try:
            if os.name=='nt':
                tmp.rename(dest)
            else:
                os.link(tmp,dest)
            return dest.name
        except FileExistsError:
            continue

def staging_file(out):
    log=out/'log'
    log.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=log,prefix='gb-',suffix='.part',delete=False) as f:
        return Path(f.name)

def save_verified(out,stem,a,result,alpha,icc,boxes):
    allowed=np.zeros(a.shape[:2],bool)
    for x,y,r,b in boxes:allowed[y:b,x:r]=True
    image=Image.fromarray(result)
    if alpha is not None:image.putalpha(alpha)
    tmp=staging_file(out)
    try:
        image.save(tmp,format='PNG',compress_level=3,icc_profile=icc)
        with Image.open(tmp) as saved:
            if saved.size!=(a.shape[1],a.shape[0]):raise ValueError('尺寸校验失败')
            if alpha is not None and saved.getchannel('A').tobytes()!=alpha.tobytes():
                raise ValueError('透明度校验失败')
            if icc and saved.info.get('icc_profile')!=icc:raise ValueError('色彩配置校验失败')
            diff=np.any(np.asarray(saved.convert('RGB'))!=a,axis=2)
            if np.any(diff&~allowed):raise ValueError('框外像素校验失败')
        return publish(tmp,out,stem,'.png'),int(diff.sum())
    finally:
        if tmp.exists():tmp.unlink()

def stem_for(p):
    stem=p.stem
    while Path(stem).suffix.lower() in EXT:
        stem=Path(stem).stem
    stem=stem.rstrip(' .') or 'image'
    return stem

def process(it,out,args):
    if not it.boxes:
        return ('参考图，仅读取' if it.size==612 else '未识别，跳过','','','','')
    a,alpha,icc=it.read()
    name=stem_for(it.p)
    if args.preview:
        preview=Image.fromarray(a)
        draw=ImageDraw.Draw(preview)
        for x,y,r,b in it.boxes:
            draw.rectangle((x,y,r-1,b-1),outline='red',width=max(1,it.w//800))
        preview.thumbnail((1500,1500))
        tmp=staging_file(out)
        try:
            preview.save(tmp,format='JPEG',quality=92)
            filename=publish(tmp,out,name+'_preview','.jpg')
        finally:
            tmp.unlink(missing_ok=True)
        return ('仅预览',filename,'','','')
    if args.paired_only and not it.ref:return ('缺少有效参考，跳过','','','','')
    ref=it.ref.read()[0] if it.ref else None
    it.weights=[]
    if it.ref and it.mode=='模板定位' and args.opacity==.5:
        from inverse import rebuild
        sibling=it.peer.read()[0] if it.peer else None
        edited=rebuild(a,it.boxes,ref,sibling,it.peer.boxes if it.peer else (),stats=it.weights)
    elif it.peer is not None:
        from fusion import triple
        sibling=it.peer.read()[0]
        edited=triple(a,it.boxes,ref,sibling,it.peer.boxes,args.opacity)
    else:
        edited=restore(a,it.boxes,ref,args.opacity)
    png,changed=save_verified(out,name,a,edited,alpha,icc,it.boxes)
    mode='三图融合' if it.peer else ('配对完成' if it.ref else '单图估算')
    return (mode,png,changed,0,'通过' if alpha is not None else '无')

def cli():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',nargs='*',type=Path,help='图片或文件夹，可拖放多个')
    ap.add_argument('--preview',action='store_true',help='仅生成定位预览与报告')
    ap.add_argument('--box',type=int,nargs=4,action='append',metavar=('X','Y','W','H'),help='手动处理框，可重复')
    ap.add_argument('--opacity',type=float,default=.5,help='灰底不透明度，默认 0.5')
    ap.add_argument('--manifest',type=Path,help='可选 CSV，包含 path 和 asset_id')
    ap.add_argument('--out',type=Path,help='输出目录')
    ap.add_argument('--no-open',action='store_true',help='关闭运行后自动打开目录')
    sel=ap.add_mutually_exclusive_group()
    sel.add_argument('--paired-only',action='store_true',help='只输出参考图校验通过的结果')
    sel.add_argument('--single',action='store_true',help='禁用配对，用于单图估算')
    args=ap.parse_args()
    if not .1<=args.opacity<=.85:ap.error('opacity 0.1–0.85')
    args.manual_ref=bool(args.box and args.single)
    return args

def run():
    args=cli()
    manifest=P.read_manifest(args.manifest)
    files={}
    missing=[]
    for src in args.source or ([*manifest] if manifest else [ROOT/'input']):
        if not src.exists():
            missing.append(src)
            continue
        for p in ([src] if src.is_file() else sorted(src.iterdir())):
            if p.is_file() and p.suffix.lower() in EXT:files[p.resolve()]=None
    for p in missing:print('找不到路径',p)
    if not files:
        print('请把图片或文件夹拖到 GettyBatch.exe 上，或在 EXE 旁新建 input 文件夹。')
        print('建议同时提供同一张图的 612、1024、2048 版。支持 JPG、PNG、WebP、BMP、TIFF。')
        return 1
    out=args.out or ROOT/'output'
    try:out.mkdir(parents=True,exist_ok=True)
    except PermissionError:
        if args.out:raise
        out=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'GettyBatch'/'output'
        out.mkdir(parents=True,exist_ok=True)
    print(f'正在核对 {len(files)} 个文件。请保留输入文件直到结束。',flush=True)
    items=[]
    errors={}
    for p in files:
        try:items.append(P.Item(p,manifest.get(p),args))
        except Exception as e:errors[p]=str(e)
    if not args.single:P.pair(items)
    done=paired=0
    with open_report(out) as f:
        writer=csv.writer(f)
        writer.writerow(['文件','状态','输出','修改像素','框外变化','透明度','图组','参考文件','宽','高','模板分数','定位','区域 x1 y1 x2 y2 右下不含','配准','哈希距离','ECC','最大位移 612尺度','配准区MAE','局部MAE峰值','互补原图','双大图ECC','双大图位移_612尺度','2048亮度细节权重%','1024亮度细节权重%','612亮度回退权重%'])
        for p in missing:writer.writerow([str(p),'路径不存在'])
        for p,e in errors.items():writer.writerow([str(p),'读取失败 '+e])
        for it in items:
            try:row=process(it,out,args)
            except Exception as e:
                errors[it.p]=str(e)
                row=('失败 '+str(e),'','','','')
            print(it.p.name,row[0],flush=True)
            done+=int(row[0] in ('三图融合','配对完成','单图估算','仅预览'))
            paired+=int(row[0] in ('三图融合','配对完成'))
            writer.writerow([str(it.p),*row,it.group,str(it.ref.p) if it.ref else '',it.w,it.h,round(it.score,4),it.mode,it.boxes,
                            it.reason if it.size!=612 else '',*(it.metrics or ['']*5),str(it.peer.p) if it.peer else '',*(it.cross[:2] if it.cross else ('','')),*getattr(it,'weights',[])])
            f.flush()
    print(f'完成 {done} 张，其中配对输出 {paired} 张。跳过和错误详见 {f.name}。')
    print(out)
    if os.name=='nt' and not args.no_open and not os.environ.get('GETTY_TEST'):
        try:os.startfile(str(out))
        except OSError:pass
    return 1 if errors or missing else 0

if __name__=='__main__':
    sys.exit(run())

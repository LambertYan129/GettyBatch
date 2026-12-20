"""Offline GettyBatch desktop worker. UTF-8 JSON messages over anonymous pipes."""
import sys,os,json,csv,traceback
from pathlib import Path
from types import SimpleNamespace
from PIL import Image,ImageOps
import app, pairing as P
ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'cache'
CANCEL=ROOT/'cancel'
def tell(event,**fields):
    print(json.dumps(dict(event=event,**fields),ensure_ascii=True),flush=True)

def readable(it):
    with Image.open(it.p) as im:
        if im.format in ('JPEG','PNG','BMP') and im.getexif().get(274,1)==1 and abs(im.info.get('dpi',(96,96))[0]-im.info.get('dpi',(96,96))[1])<1:
            return str(it.p)
        tmp=CACHE/(str(it.idx)+'.png')
        ImageOps.exif_transpose(im).convert('RGBA' if it.opaque==False else 'RGB').save(tmp,compress_level=1)
        return str(tmp)

def scan(paths):
    P.small.cache_clear()
    CACHE.mkdir(exist_ok=True)
    items=[]
    rows=[]
    seen=set()
    messages=[]
    for name in paths:
        path=Path(name)
        try:
            if not path.exists():raise FileNotFoundError(name)
            entries=sorted(path.iterdir()) if path.is_dir() else [path]
            for f in entries:
                if f.is_file() and f.suffix.lower() in app.EXT:seen.add(f.resolve())
        except OSError as e:messages.append(str(e))
    if not seen:
        tell('list',rows=[],info='没有找到支持的图片。'+(' '+messages[0] if messages else ''))
        return []
    seen=sorted(seen,key=lambda p:(p.name.lower(),str(p)))
    refs={}
    for k,p in enumerate(seen):
        if CANCEL.exists():break
        tell('progress',text='正在读取图片',n=k+1,total=len(seen))
        row=dict(src=str(p),name=p.name,kind='fail',label='读取失败',display='',thumb='',box=[],dim='',size=0,note='',result='',key='')
        try:
            it=P.Item(p,'',SimpleNamespace(box=None))
            if it.size==612 and it.key:
                # Same ID, identical bytes and two input folders: keep one reference.
                if it.key in refs and refs[it.key].read_bytes()==p.read_bytes():continue
                refs[it.key]=p
            it.idx=len(rows)
            display=readable(it)
            t=CACHE/(str(it.idx)+'-t.png')
            with Image.open(display) as im:
                im.thumbnail((120,100))
                im.save(t)
            row.update(dim=f'{it.w} × {it.h}',w=it.w,h=it.h,size=it.size,key=it.key,display=display,thumb=str(t),box=it.boxes)
            items.append(it)
        except Exception as e:row['note']=str(e)
        rows.append(row)
    tell('progress',text='正在校验配对',n=0,total=0)
    P.pair(items)
    for it in items:
        if it.size==612:
            state=('ref','参考图','只用于配对，不生成输出')
        elif not it.boxes:
            state=('skip','未识别','未找到可信的处理区域，跳过本图')
        elif it.peer:
            state=('pair','三图融合','逐像素反算 · 2048 优先，1024 补充，612 校准与补缺')
        elif it.ref:
            state=('pair','双图配对','参考图  '+it.ref.p.name)
        else:
            state=('solo','单图估算',it.reason+'，可补充同一画面的 612 版')
        rows[it.idx].update(kind=state[0],label=state[1],note=state[2])
    # Group adjacent sizes and prefer a target for the first visible selection.
    order={it.idx:it.group for it in items}
    for k,row in enumerate(rows):row['index']=k
    rows.sort(key=lambda row:(order.get(row['index'],'Z'),-row['size']))
    tell('list',rows=rows,info=('已中止导入，保留已读图片' if CANCEL.exists() else (messages[0] if messages else '')))
    return items

def export(items,req):
    size=req['size']
    targets=[i for i in items if i.boxes and i.size!=612 and (not size or i.size==size) and (i.ref or not req['paired'])]
    if not targets:raise ValueError('没有符合选项的目标图片。')
    folder=Path(req['out'])
    opts=SimpleNamespace(preview=False,paired_only=req['paired'],opacity=.5)
    count=errors=0
    with app.open_report(folder) as f:
        wr=csv.writer(f)
        wr.writerow(['文件','状态','输出','修改像素','框外变化','透明度','图组','参考文件','宽','高','模板分数','定位','区域 x1 y1 x2 y2 右下不含','配准','哈希距离','ECC','最大位移 612尺度','配准区MAE','平滑局部MAE峰值','互补原图','双大图ECC','双大图位移_612尺度','2048亮度细节权重%','1024亮度细节权重%','612亮度回退权重%'])
        for j,it in enumerate(targets):
            if CANCEL.exists():break
            tell('progress',text='正在导出 PNG',n=j+1,total=len(targets))
            try:
                result=app.process(it,folder,opts)
                if not result[1]:raise ValueError(result[0])
                count+=1
                note='框外变化 0 像素'
                if it.weights:
                    note+='  ·  亮度权重  2048 %.0f%%  /  1024 %.0f%%  /  612 %.0f%%'%tuple(it.weights)
                tell('done',src=str(it.p),path=str(folder/result[1]),note=note)
            except Exception as e:
                errors+=1
                result=('失败 '+str(e),'','','','')
                tell('done',src=str(it.p),path='',note=str(e))
            wr.writerow([str(it.p),*result,it.group,str(it.ref.p) if it.ref else '',it.w,it.h,round(it.score,4),it.mode,it.boxes,it.reason,*(it.metrics or ['']*5),str(it.peer.p) if it.peer else '',*(it.cross[:2] if it.cross else ('','')),*getattr(it,'weights',[])])
            f.flush()
    tell('finish',folder=str(folder),report=Path(f.name).name,count=count,errors=errors,stopped=count+errors<len(targets))

def main():
    items=[]
    for line in sys.stdin:
        try:
            req=json.loads(line)
            if req['cmd']=='quit':break
            if req['cmd']=='scan':
                items=[]
                items=scan(req['paths'])
            elif req['cmd']=='export':export(items,req)
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            tell('error',text=str(e))
if __name__=='__main__':main()
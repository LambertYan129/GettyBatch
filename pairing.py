"""Match independently exported frames. No network, OCR or learned features."""
from pathlib import Path
import csv, re
from functools import lru_cache
import numpy as np
import cv2
from PIL import Image, ImageOps
import legacy

SIZES=(612,1024,2048)
def decode(p):
    with Image.open(p) as im:
        if im.mode not in ('L','RGB','RGBA') or getattr(im,'n_frames',1)!=1:
            raise ValueError('只支持单帧 RGB / RGBA / 灰度')
        if min(im.size)<100 or max(im.size)>16000 or im.width*im.height>40000000:
            raise ValueError('尺寸超限')
        im=ImageOps.exif_transpose(im)
        alpha=im.convert('RGBA').getchannel('A') if im.mode=='RGBA' or 'transparency' in im.info else None
        return np.array(im.convert('RGB')),alpha,im.info.get('icc_profile')

def gray(a):
    return cv2.cvtColor(a,cv2.COLOR_RGB2GRAY)

def corner_box(g,key,big):
    # Digit strokes sit well inside the grey rectangle. Its right edge
    # depends on the number of digits, not the canvas aspect ratio.
    h,w=g.shape
    y,b,r=(h-57,h-28,190) if big else (h-29,h-13,92)
    tile=g[y:b,:r]
    band=tile[5:24,29:175] if big else tile[3:13,14:85]
    bright=band>202
    if not .055<bright.mean()<.61 or np.percentile(band,96)<218:return
    occupied=np.sum(bright,axis=0)>=(3 if big else 1)
    if occupied[:10].sum()<2 or occupied.sum()<len(occupied)*.28:return
    end=int(np.flatnonzero(occupied)[-1])+(29 if big else 14)
    if (166 if big else 80)<=end:digits=10
    elif (151 if big else 73)<=end:digits=9
    else:return
    if key.isdecimal() and len(key)!=digits:return
    return (0,y,r-(10-digits)*(14 if big else 7),b)

def detector(a,key=''):
    g=gray(a)
    h,w=g.shape
    size=max(w,h)
    if size==612:
        return 0.,[],'低分辨率参考'
    if size in (1024,2048):
        big=size==2048
        width,height,dx,dy,k=(820,147,21,24,294) if big else (412,78,13,12,146)
        x=w-width
        y=round(2*h/3)-height//2
        if x<0 or y<3 or y+height+3>h:return 0.,[],'画幅不适用'
        ref=cv2.imdecode(np.frombuffer(legacy.base64.b64decode(legacy.TEMPLATE),np.uint8),0)
        tmpl=legacy.scaled(ref,k,round(k*ref.shape[0]/ref.shape[1]))
        roi=g[y:y+height,x:x+dx+k+8]
        white=np.clip((roi.astype('f')-153)*2.5,0,255).astype('uint8')
        _,sc,_,(i,j)=cv2.minMaxLoc(cv2.matchTemplate(white,tmpl,cv2.TM_CCOEFF_NORMED))
        if sc<.81 or i!=dx or abs(j-dy)>2:
            return sc,[],'版式不符'
        y+=j-dy
        boxes=[(x,y,w,y+height)]
        idbox=corner_box(g,key,big)
        if idbox:boxes.append(idbox)
        return sc,boxes,'模板定位'
    sc,boxes=legacy.detect(g)
    if sc<.80:boxes=[]
    return sc,boxes,'多尺度估算'

def thumb(a):
    h,w=a.shape[:2]
    s=612/max(h,w)
    return cv2.resize(a,(round(w*s),round(h*s)),interpolation=cv2.INTER_AREA)

def phash(a):
    sm=cv2.resize(gray(a),(32,32),interpolation=cv2.INTER_AREA)
    co=cv2.dct(sm.astype('f'))[:8,:8].flatten()[1:]
    return int(''.join('1' if v else '0' for v in co>np.median(co)),2)

def read_manifest(p):
    rows={}
    if p:
        with p.open(encoding='utf-8-sig',newline='') as f:
            rd=csv.DictReader(f)
            if not {'path','asset_id'}<=set(rd.fieldnames or []):
                raise ValueError('清单必须有 path,asset_id 两列')
            for i,r in enumerate(rd,2):
                name=(r['path'] or '').strip()
                key=(r['asset_id'] or '').strip()
                if not name or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',key):
                    raise ValueError(f'第 {i} 行路径或编号无效')
                file=Path(name)
                if str(file).startswith(('\\\\','//')):raise ValueError('请使用本地文件')
                file=(p.parent/file).resolve()
                if file in rows and rows[file]!=key:raise ValueError('同一文件有多个编号')
                rows[file]=key
    return rows

class Item:
    def __init__(self,p,key,args):
        self.p=p
        m=re.fullmatch(r'gettyimages-(\d+)-\d+x\d+',p.stem,re.I)
        self.key=key or (m[1] if m else '')
        if m and key and key!=m[1]:raise ValueError('清单与文件名编号冲突')
        a,alpha,_=decode(p)
        self.h,self.w=a.shape[:2]
        self.size=max(self.w,self.h)
        self.opaque=alpha is None or alpha.getextrema()[0]==255
        self.hash=phash(a)
        if args.box and not (self.size==612 and not args.manual_ref):
            self.score,self.boxes,self.mode=1.,[(x,y,x+w,y+h) for x,y,w,h in args.box],'手动'
        else:self.score,self.boxes,self.mode=detector(a,self.key)
        for x,y,r,b in self.boxes:
            if not(0<=x<r<=self.w and 0<=y<b<=self.h and b-y>=5 and r-x>=10):
                raise ValueError('处理框越界或过小')
        self.peer=None
        self.cross=None
        self.ref=None
        self.reason='无参考'
        self.metrics=None
        self.group=''
        self.stamp=(p.stat().st_size,p.stat().st_mtime_ns)

    def read(self):
        if self.stamp!=(self.p.stat().st_size,self.p.stat().st_mtime_ns):
            raise ValueError('文件在扫描后已变化')
        return decode(self.p)

@lru_cache(maxsize=10)
def small(it):
    return thumb(it.read()[0])

def compare(a,b):
    A,B=small(a),small(b)
    h,w=A.shape[:2]
    B=cv2.resize(B,(w,h),interpolation=cv2.INTER_LINEAR)
    mask=np.ones((h,w),np.uint8)
    for it in (a,b):
        for x,y,r,u in it.boxes:
            mask[max(0,int(y*h/it.h)-7):int(u*h/it.h)+8,max(0,int(x*w/it.w)-7):int(r*w/it.w)+8]=0
    if mask.mean()<.55:return None
    g=gray(A)
    if g[mask>0].std()<9:return None
    try:
        ecc,M=cv2.findTransformECC(g,gray(B),np.eye(2,3,dtype='f'),cv2.MOTION_AFFINE,
               (cv2.TERM_CRITERIA_COUNT|cv2.TERM_CRITERIA_EPS,35,1e-6),mask)
    except cv2.error:return None
    corners=np.float32([[0,0],[w,0],[0,h],[w,h]])
    shift=np.linalg.norm(corners@M[:,:2].T+M[:,2]-corners,axis=1).max()
    err=np.abs(A.astype('f')-B).mean(2)
    avg=float(err[mask>0].mean())
    # Suppress resampling aliasing on fine textures such as stadium seats.
    # Keep the raw full-image gate above and check local structure separately.
    structure=np.abs(cv2.GaussianBlur(A.astype('f')-B,(9,9),1.45)).mean(2)
    grid=cv2.resize(structure*mask,(12,12),interpolation=cv2.INTER_AREA)
    den=cv2.resize(mask.astype('f'),(12,12),interpolation=cv2.INTER_AREA)
    peak=float((grid[den>.5]/den[den>.5]).max())
    return (round(ecc,7),round(float(shift),4),round(avg,4),round(peak,4))

def pair(items):
    for it in items:
        it.peer=it.cross=it.ref=it.metrics=None
        it.reason='无参考'
    groups=[]
    for size in SIZES:
        for it in (a for a in items if a.size==size):
            candidates=[]
            for group in groups:
                if size in group or 612 not in group:continue
                anchor=next(iter(group.values()))
                if any(x.key and it.key and x.key!=it.key for x in group.values()):continue
                if not it.opaque or not anchor.opaque:continue
                if abs(anchor.w/anchor.h/(it.w/it.h)-1)>.003:continue
                dist=(anchor.hash^it.hash).bit_count()
                if dist>18:continue
                metrics=compare(it,anchor)
                if metrics is None:continue
                ecc,delta,mae,peak=metrics
                if ecc>=.995 and delta<=.35 and mae<=8 and peak<=9:
                    candidates.append((group,dist,metrics))
                elif it.metrics is None:
                    it.reason='配准未通过'
            if len(candidates)==1:
                group,dist,m=candidates[0]
                it.metrics=(dist,*m)
                group[size]=it
                if 612 in group and it.boxes:
                    ref=group[612]
                    x,y,r,u=it.boxes[0]
                    q=small(it)
                    z=cv2.resize(small(ref),(q.shape[1],q.shape[0]))
                    section=np.s_[round(y*q.shape[0]/it.h):round(u*q.shape[0]/it.h),
                                  round(x*q.shape[1]/it.w):round(r*q.shape[1]/it.w)]
                    # Reject an identical downscaled copy of the marked source.
                    difference=np.abs(q[section].astype('f')-z[section]).mean()
                    if not ref.boxes and difference>max(8,m[2]+3):
                        it.ref=ref
                        it.reason='通过'
                    else:it.reason='参考图疑似带标'
            else:
                if candidates:it.reason='候选不唯一'
                groups.append({size:it})
    groups.extend([{i.size:i} for i in items if i.size not in SIZES])
    for n,group in enumerate(groups,1):
        for it in group.values():it.group=f'G{n:04}'
        if not all(k in group for k in SIZES):continue
        m,h=group[1024],group[2048]
        if not (m.ref is h.ref is group[612] and m.mode==h.mode=='模板定位'):continue
        # Three pairwise tests: each large frame against the clean reference,
        # and a tighter cross-scale test between the two detail exposures.
        check=compare(m,h)
        if not check:continue
        ecc,shift,mean,peak=check
        if ecc>=.998 and shift<=.135 and mean<=6 and peak<=7:
            m.peer,h.peer=h,m
            m.cross=h.cross=check
    return groups

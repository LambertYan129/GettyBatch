"""Estimate transmission and additive veil separately, then invert at source resolution."""
from pathlib import Path
from functools import lru_cache
from restore import np,cv2,luminance,blur,byte,match_rim
from fusion import unit,transport

@lru_cache(maxsize=1)
def calibration():
    with np.load(Path(__file__).with_name('matte.npz'),allow_pickle=False) as f:
        return {k:f[k] for k in f.files}

def grad(a):
    return cv2.magnitude(cv2.Sobel(a,-1,1,0,scale=.125),cv2.Sobel(a,-1,0,1,scale=.125))

def invert(a,ref,size,corner=False,debug=None):
    scale=size/612
    a=a.astype('f')
    z=luminance(a)
    l=luminance(ref)
    h,w=l.shape
    data=calibration()
    n=str(size)
    fixed=np.zeros_like(l) if corner else data['white'+n].astype('f')/255.
    # Check the alignment of the invariant layer before unmixing its edges.
    aligned=not corner and np.mean(z[fixed>.96]>210)>=.9
    if not aligned:fixed*=0
    open_=1-fixed
    y=(z-255*fixed)/np.maximum(.12,open_)
    delta=y-.5*l
    # Variable photographer names and numbers are estimated separately.
    band=np.ones_like(l)
    if aligned:
        band[:(81 if size==2048 else 42)]=0
        band[(133 if size==2048 else 71):]=0
    seed=np.maximum(unit((delta-64)/22),unit((y-182)/15))
    over=np.maximum(fixed,seed*band)
    danger=cv2.dilate((over>.35).astype('f'),np.ones((3,3),np.uint8))
    conf=unit((open_-.45)/.45)*(1-seed*band)*unit((197-y)/15)
    conf*=1-danger*band
    conf*=1-.48*danger
    conf*=unit((y+4)/13)
    conf*=1.-.7*unit((fixed-.14)/.21)
    sigma=scale*.88
    weight=blur(conf,sigma)
    usable=np.maximum(weight,.001)
    def mean(value):
        return blur(value*conf,sigma)/usable
    yy,ll=mean(y),mean(l)
    if corner:
        t=np.full_like(y,.505)
        veil=np.full_like(y,50.)
        white=unit((y-.505*l-58)/np.maximum(58,205-.505*l))
        conf*=unit((.14-white)/.10)
        edge=np.zeros_like(y)
    else:
        prior=data['prior'+n].astype('f')/400
        ratio=(yy+.4*prior)/(ll+100.4)
        ratio=unit(weight/.14)*ratio+(1-unit(weight/.14))*prior
        t=np.interp(ratio,np.linspace(.15,.55,17),data['gain'+n]).astype('f')
        veil=yy-t*ll
        # Gray patterns are different on every photograph. Detect abrupt changes
        # of transmission that do not coincide with real edges in the reference.
        field=yy-.50*ll
        structure=grad(blur(l,.7*sigma))*sigma
        edge=unit((grad(field)*sigma-.85-.32*structure)/3.35)
        edge=cv2.dilate(edge,np.ones((3,3),np.uint8))
        white=fixed+open_*band*unit((y-t*l-veil-9)/np.maximum(45,255-t*l-veil-9))
        conf*=1-band*unit((white-.05)/.14)
    # y = t * source + veil. Only recover samples with enough transmission.
    raw=(y-veil)/np.maximum(t,.19)
    d=raw-l
    texture=blur((l-blur(l,.78*scale))**2,scale)
    contrast=np.sqrt(texture)
    local=blur((y-blur(y,.85))**2*conf,1.8)/np.maximum(.01,blur(conf,1.8))
    fine=np.sqrt(local)*unit((blur(conf,2.4)-.88)/.115)
    limit=np.minimum(108,4+3.75*contrast+1.65*fine)
    reliability=conf*unit((weight-.15)/.60)*unit((t-.16)/.18)*(1-edge*.99)
    reliability*=unit((limit*1.75-np.abs(d))/(limit*.85))
    # In the absence of real texture, amplification mostly reveals compression.
    # Smooth the least certain frequencies of the inverted image in place.
    # An untextured part of a 2048 frame can still supply its native mid-band.
    v=np.clip(d,-limit,limit)
    close=blur(reliability,.76)
    low=blur(reliability*v,.76)/np.maximum(.001,close)
    e=blur((v-low)**2*reliability,1.8)/np.maximum(.05,blur(reliability,1.8))
    # Use data from the large frame itself to protect fabric and other microtexture.
    noise=1.31/np.maximum(.21,t)
    keep=unit((e-1.7*noise**2)/(e+noise**2))
    keep=np.maximum(keep,texture/(texture+67.))
    value=low+keep*(v-low)
    flat=unit(1-contrast/4.)
    value+=flat*(blur(value*reliability,1.13)/np.maximum(.01,blur(reliability,1.13))-value)*.65
    reliability*=unit((t-.16)/.15)*unit((close-.16)/.61)
    if not corner:
        reliability*=1.-.80*flat*unit(1.-fine/2.6)*unit((grad(field)*sigma-.33)/.95)
    # JPEG colour samples are shared across pixels. Suppress leaked letter colour.
    chroma=a-z[:,:,None]
    c0=ref-l[:,:,None]
    diff=chroma/np.maximum(t[:,:,None],.28)-c0
    qc=cv2.erode(conf,np.ones((5,5),np.uint8))
    qc*=unit((t-.26)/.16)*unit((49-np.max(np.abs(diff),2))/26)*(1-edge)
    qc[:3]=qc[-3:]=0
    qc[:,:3]=0
    if not corner:qc[:,-1:]=0
    color=blur(diff*qc[:,:,None],.72)
    cw=blur(qc,.72)
    if debug is not None:debug.update(alpha=1-t*(1-white),white=white,t=t,veil=veil,q=reliability)
    return value,reliability,color,cw

def tile(a,boxes,ref,j,debug=None):
    x,y,r,b=boxes[j]
    sl=np.s_[y:b,x:r]
    return invert(a[sl],ref[sl],max(a.shape[:2]),j!=0,debug)

def project(source,ref,values,sbox,dst,dbox):
    x,y,r,b=sbox
    h,w=source.shape[:2]
    left,top,right,bottom=max(0,x-12),max(0,y-12),min(w,r+12),min(h,b+12)
    sl=np.s_[top:bottom,left:right]
    diff=source[sl].astype('f')-ref[sl]
    d=luminance(diff)
    c=diff-d[:,:,None]
    q=np.ones_like(d)
    q[max(0,y-top-1):b-top+1,max(0,x-left-1):r-left+1]=0
    cq=q.copy()
    s=np.s_[y-top:b-top,x-left:r-left]
    d[s],q[s],c[s],cq[s]=values
    args=(source.shape,dst.shape,(left,top,right,bottom),dbox)
    value,valid=transport(d,q,*args)
    cx=[transport(c[:,:,k]/np.maximum(.001,cq),cq,*args) for k in range(3)]
    return value,valid,np.stack([a[0] for a in cx],2)*cx[0][1][:,:,None],cx[0][1]

def rebuild(a,boxes,reference,other=None,other_boxes=(),stats=None,debug=None):
    def up(pic):
        return cv2.resize(reference.astype('f'),(pic.shape[1],pic.shape[0]),interpolation=cv2.INTER_CUBIC)
    base=up(a)
    if other is not None:aux=up(other)
    size=max(a.shape[:2])
    out=a.copy()
    counts=np.zeros(3,'d')
    for j,box in enumerate(boxes):
        x,y,r,b=box
        sl=np.s_[y:b,x:r]
        info={} if debug is not None else None
        direct=tile(a,boxes,base,j,info)
        if other is not None and j<len(other_boxes):
            second=tile(other,other_boxes,aux,j)
            second=project(other,aux,second,other_boxes[j],a,box)
        else:
            second=tuple(np.zeros_like(t) for t in direct)
        if size==2048:
            high,medium=direct,second
        else:
            high,medium=second,direct
            # Projection can lose sub-pixel contrast on the 1024 canvas.
            loss=unit(np.abs(high[0]-medium[0])/(10.+np.abs(high[0])))
            high=(high[0],high[1]*(1-.45*loss*medium[1]),*high[2:])
        d,q,c,cw=high
        u,p,k,kw=medium
        # Use the next resolution only for the unsupported fraction of each pixel.
        hm=(1-q)*p
        lo=(1-q)*(1-p)
        counts+=[q.sum(),hm.sum(),lo.sum()]
        signal=q*d+hm*u
        # Carry gradients across opaque thin strokes where nearby samples agree.
        l=luminance(base[sl])
        rem=signal.copy()
        links=[]
        denom=np.full_like(l,.34)
        for axis in (0,1):
            for stepdir in (-1,1):
                w=1/(1+((np.roll(l,stepdir,axis)-l)/9)**2)
                if axis==0:w[0 if stepdir>0 else -1]=0
                else:w[:,0 if stepdir>0 else -1]=0
                links.append((w,stepdir,axis))
                denom+=w
        for step in range(5):
            numer=np.zeros_like(l)
            for w,stepdir,axis in links:
                numer+=w*np.roll(rem,stepdir,axis)
            rem=signal+lo*numer/denom
        signal=rem
        # Bound the local slope estimated across unrecoverable edges.
        u=l-blur(l,size/1120)
        local=blur(u*u,size/760)
        corr=blur(u*signal,size/760)
        slope=np.clip(corr/(local+12.),-.25,.45)
        signal+=lo*slope*u*.9
        color=c+(1-cw[:,:,None])*k
        # Propagate weak colour residuals across thin opaque strokes.
        den=cw+(1-cw)*kw
        chroma=base[sl]-luminance(base[sl])[:,:,None]
        dc=blur(chroma,size/950)-chroma
        color+=((1-den)[:,:,None])*(.75*blur(color,size/850)/np.maximum(.35,blur(den,size/850))[:,:,None]+.29*dc)
        region=byte(base[sl]+signal[:,:,None]+.75*np.clip(color,-26,26))
        out[sl]=match_rim(region,a,base,box,size/612)
        if debug is not None:
            info.update(weights=np.stack([q,hm,lo],2))
            debug.append(info)
    if stats is not None:
        stats.extend(np.round(100*counts/max(1,counts.sum()),2).tolist())
    return out
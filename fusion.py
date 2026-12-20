"""Cross-scale, confidence-weighted residual fusion. All arrays use RGB order."""
import cv2
import numpy as np
from restore import blur, byte, luminance, match_rim

def unit(v):
    return np.clip(v,0,1)

def evidence(rgb,reference,scale,corner=False,opacity=.5):
    """Estimate detail missing from the reference at this native resolution."""
    y=luminance(rgb.astype('f'))
    l=luminance(reference)
    offset=y-(1-opacity)*l
    # Reject opaque text and its compressed boundary. Do not remove natural whites.
    threshold=opacity*(134 if corner else 152)
    bad=((offset>threshold)|(y>193)).astype('uint8')
    radius=1
    mask=1.-cv2.dilate(bad,np.ones((2*radius+1,)*2,np.uint8)).astype('f')
    sigma=scale*.76
    den=blur(mask,sigma)
    dc=blur(mask*offset,sigma)/np.maximum(den,1e-5)
    signal=(offset-dc)/(1-opacity)
    valid=mask*unit((den-.25)/.53)
    # Keep anti-aliased white strokes from crossing into the detail layer.
    valid*=1-unit((offset-(threshold-11))/11)*unit((signal-14)/23)
    # A sloping watermark edge can also appear sharp. Downweight gradients
    # which are strong in the low-pass overlay bias but weak in the reference.
    def grad(im):
        return cv2.magnitude(cv2.Sobel(im,-1,1,0,scale=.125),cv2.Sobel(im,-1,0,1,scale=.125))
    dgrad=grad(dc)*sigma
    structure=grad(blur(l,sigma*.7))*sigma
    suspect=unit((dgrad-1.6-.3*structure)/5.0)
    valid*=1-.90*cv2.dilate(suspect,np.ones((3,3),np.uint8))
    return signal,valid

def transport(signal,valid,src_shape,dst_shape,src_box,dst_box):
    """Sample pixel centres using both canvas dimensions. Ignore masked samples."""
    x,y,r,b=dst_box
    x0,y0,r0,b0=src_box
    sy,sx=src_shape[0]/dst_shape[0],src_shape[1]/dst_shape[1]
    xx=((np.arange(x,r,dtype='f')+.5)*sx-.5-x0)
    yy=((np.arange(y,b,dtype='f')+.5)*sy-.5-y0)
    mx,my=np.meshgrid(xx,yy)
    def resample(a):
        if sx>1.25:a=cv2.GaussianBlur(a,(5,5),.60,borderType=cv2.BORDER_CONSTANT)
        return cv2.remap(a,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
    w=resample(valid)
    v=resample(valid*signal)/np.maximum(w,1e-4)
    return v,unit((w-.32)/.56)

def fuse(base,direct,other,scale,corner=False):
    """Keep fine-scale detail separate from the shared medium-frequency band."""
    v,q=direct
    u,p=other
    l=luminance(base)
    energy=blur((l-blur(l,.78*scale))**2,scale)
    t=np.sqrt(np.maximum(0,energy))
    # Restrict injected contrast on low-texture areas and inconsistent derivatives.
    bound=np.minimum(73,4+2.7*t)
    v=np.clip(v,-bound,bound)
    u=np.clip(u,-bound,bound)
    if scale>2:
        fine,conf,mid,mc=v,q,u,p
        # Compare at the coarser sampling interval. Never replace the finest band
        # with a 1024 upsample if the 2048 sample is reliable.
        d=blur(conf,1.04)
        coarse=blur(conf*fine,1.04)/np.maximum(.001,d)
        agree=unit(1-np.abs(coarse-mid)/(6+1.25*t))
        correction=fine+mc*.32*(mid-coarse)*agree
        combined=conf*correction+(1-conf)*mc*mid
    else:
        # The 2048 source is anti-aliased before projection. Its missing letters
        # and JPEG blocks need not coincide with those of the 1024 source.
        fine,conf,mid,mc=u,p,v,q
        agree=unit(1-np.abs(fine-mid)/(7+1.35*t))
        combined=conf*(1-mc)*fine+mc*(1-conf)*mid+mc*conf*(.54*fine+.46*mid)
    agreement=agree*conf*mc
    strength=energy/(energy+15-10*agreement)
    if corner:strength*=.83
    correction=combined*strength
    chroma=base-l[:,:,None]
    cblur=blur(chroma,.65*scale)
    smooth=unit((np.max(np.abs(cblur-chroma),axis=2)-2)/8)*unit(1-t/16)
    return byte(base+correction[:,:,None]+smooth[:,:,None]*(cblur-chroma)*.48)

def chromatic(pixels,base,valid,opacity):
    a=pixels.astype('f')
    delta=(a-luminance(a)[:,:,None])/(1-opacity)-(base-luminance(base)[:,:,None])
    # Chroma is sampled more coarsely by JPEG. Discard text fringes.
    q=cv2.erode(valid,np.ones((5,5),np.uint8))
    q*=unit((55-np.max(np.abs(delta),axis=2))/29)
    q[:3]=q[-3:]=0
    q[:,:3]=0
    return blur(delta*q[:,:,None],.78),blur(q,.78)

def triple(a,boxes,reference,other,other_boxes,opacity=.5):
    h,w=a.shape[:2]
    oh,ow=other.shape[:2]
    scale=max(h,w)/612
    oscale=max(oh,ow)/612
    base=cv2.resize(reference.astype('f'),(w,h),interpolation=cv2.INTER_CUBIC)
    aux=cv2.resize(reference.astype('f'),(ow,oh),interpolation=cv2.INTER_CUBIC)
    out=a.copy()
    for j,box in enumerate(boxes):
        x,y,r,b=box
        sl=np.s_[y:b,x:r]
        corner=j>0
        direct=evidence(a[sl],base[sl],scale,corner,opacity)
        if j<len(other_boxes):
            ob=other_boxes[j]
            x0,y0,r0,b0=ob
            ot=np.s_[y0:b0,x0:r0]
            signal,q=evidence(other[ot],aux[ot],oscale,corner,opacity)
            # The uncovered slivers beside the other banner are clean measurements.
            pad=11
            left=max(0,x0-pad)
            right=min(ow,r0+pad)
            top=max(0,y0-pad)
            bottom=min(oh,b0+pad)
            extra=np.s_[top:bottom,left:right]
            d=luminance(other[extra].astype('f'))-luminance(aux[extra])
            valid=np.ones_like(d)
            valid[max(0,y0-top-1):b0-top+1,max(0,x0-left-1):r0-left+1]=0
            inside=np.s_[y0-top:b0-top,x0-left:r0-left]
            d[inside]=signal
            valid[inside]=q
            peer=transport(d,valid,(oh,ow),(h,w),(left,top,right,bottom),box)
            region=fuse(base[sl],direct,peer,scale,corner)
            if not corner:
                if scale>2:
                    color,_=chromatic(a[sl],base[sl],direct[1],opacity)
                else:
                    data,_=chromatic(other[ot],aux[ot],q,opacity)
                    color=np.stack([transport(data[:,:,k],np.ones_like(q), (oh,ow),(h,w),ob,box)[0] for k in range(3)],axis=2)
                region=byte(region.astype('f')+np.clip(color,-24,24)*.63)
        else:
            from restore import paired
            region=paired(a[sl],base[sl],opacity,scale,corner)
        out[sl]=match_rim(region,a,base,box,scale)
    return out

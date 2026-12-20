"""Spatial-domain restoration. No inference, training or network calls."""
import cv2
import numpy as np

def blur(u,s):
    return cv2.GaussianBlur(u,(0,0),s,borderType=cv2.BORDER_REFLECT)

def luminance(rgb):
    return cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)

def byte(x):
    return np.clip(np.rint(x),0,255).astype(np.uint8)

def paired(original,base,opacity,scale,corner=False):
    # Neutral overlays preserve part of the luminance and colour gradients.
    # Use normalised convolution so letters never enter the local estimate.
    a=original.astype('f')
    z=luminance(a)
    l=luminance(base)
    gain=1-opacity
    residual=z-gain*l
    blocked=(z>187)|(residual>opacity*(133 if corner else 154))
    rad=2 if scale>2 else 1
    valid=1-cv2.dilate(blocked.astype('uint8'),np.ones((2*rad+1,)*2,np.uint8)).astype('f')
    sigma=.5*scale
    support=blur(valid,sigma)
    def hp(value):
        return value-blur(valid*value,sigma)/np.maximum(.001,support)
    weight=valid*np.clip((support-.43)*2.2,0,1)
    # Edge energy at the reference scale bounds any injected detail.
    texture=np.sqrt(np.maximum(0,blur((l-blur(l,.78*scale))**2,scale)))
    strength=texture**2/(texture**2+34.)
    limit=np.minimum(47,2+texture*1.65)
    ydelta=hp(residual)/gain
    correction=weight*strength*np.clip(ydelta,-limit,limit)
    # Smooth only chroma discontinuities in regions with colour noise.
    chroma=base-l[:,:,None]
    cblur=blur(chroma,.65*scale)
    smooth=np.clip((np.max(np.abs(cblur-chroma),axis=2)-2)/8,0,1)*np.clip(1-texture/16,0,1)
    rgb=base+correction[:,:,None]+smooth[:,:,None]*(cblur-chroma)*.48
    return byte(rgb)

def match_rim(region,original,base,box,scale):
    # Extrapolate the observed difference to the reference just inside the mask.
    # Dampen chroma bleed in the very first JPEG sample using adjacent pixels.
    x,y,r,b=box
    h,w=region.shape[:2]
    depth=min(h//2,w//2,max(3,round(scale*3)))
    result=region.astype('f')
    def side(out,ref,pixels,offset,start,end):
        if offset<3:return
        errors=pixels[offset-3:offset,start:end].astype('f')-ref[offset-3:offset,start:end]
        diff=.24*errors[0]+.33*errors[1]+.43*errors[2]
        border=ref[offset,start:end]-ref[offset-1,start:end]
        raw=pixels[offset-1,start:end].astype('f')+border-out[0]
        # Match only a part of the residual, preserving real image edges.
        delta=.39*np.clip(raw,-25,25)+.34*np.clip(diff,-22,22)
        fall=np.exp(-np.arange(depth,dtype='f')/(scale*.75))[:,None,None]
        out[:depth]+=fall*delta
    side(result,base,original,y,x,r)
    side(result[::-1],base[::-1],original[::-1],len(original)-b,x,r)
    side(result.transpose(1,0,2),base.transpose(1,0,2),original.transpose(1,0,2),x,y,b)
    side(result.transpose(1,0,2)[::-1],base.transpose(1,0,2)[::-1],original.transpose(1,0,2)[::-1],original.shape[1]-r,y,b)
    return byte(result)

def single(original,box,opacity,corner):
    # Approximate inverse composition for a single watermarked exposure.
    x,y,r,b=box
    z=original[y:b,x:r].astype('f')
    h,w=z.shape[:2]
    s=h/(29 if corner else 147)
    g=luminance(z)
    gain=1-opacity
    bg=103 if corner else 94
    d=[]
    if y>0:d.append(g[0]-gain*luminance(original[y-1:y,x:r])[0])
    if b<len(original):d.append(g[-1]-gain*luminance(original[b:b+1,x:r])[0])
    offset=np.clip(np.median(d),opacity*bg-8,opacity*bg+8) if d else opacity*bg
    v=byte((z-offset)/gain)
    k=max(2,round(5*s))
    level=cv2.morphologyEx(g,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*k+1,)*2))
    white=((g>183)|((g>133)&(g-level>42))).astype('uint8')
    if not corner:
        white[:round(h*.13)]=0
        white[round(h*.88):]=0
    pad=max(1,round(1.7*s))
    mask=cv2.dilate(white,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*pad+1,)*2))
    # Surround the inpainting region with real, unmodified neighbours.
    margin=max(3,round(8*s))
    u=max(0,y-margin)
    left=max(0,x-margin)
    context=original[u:b+margin,left:r+margin].copy()
    sl=np.s_[y-u:b-u,x-left:r-left]
    context[sl]=v
    masks=np.zeros(context.shape[:2],np.uint8)
    masks[sl]=mask
    repaired=cv2.inpaint(context,masks,max(2,round(4*s)),cv2.INPAINT_NS)[sl].astype('f')
    soft=blur(mask.astype('f'),max(.6,s*1.5))
    repaired+=(blur(repaired,max(.6,s*2.3))-repaired)*soft[:,:,None]
    if y>1 and b+2<=len(original):
        top=original[y-2:y,x:r].mean(0)
        bottom=original[b:b+2,x:r].mean(0)
        q=(np.arange(h,dtype='f')[:,None,None]+1)/(h+1)
        trend=top*(1-q)+bottom*q
        rim=np.exp(-np.minimum(q,1-q)*h/max(1,4*s))
        mix=.35+.5*rim if corner else .54*rim
        repaired=repaired*(1-mix)+trend*mix
    return byte(repaired)

def restore(a,boxes,reference,opacity):
    h,w=a.shape[:2]
    base=None
    if reference is not None:
        scale=max(h,w)/max(reference.shape[:2])
        base=cv2.resize(reference.astype('f'),(w,h),interpolation=cv2.INTER_CUBIC)
    out=a.copy()
    for box in boxes:
        x,y,r,b=box
        corner=(r-x<w*.2 and b-y<h*.06)
        if base is not None:
            region=paired(a[y:b,x:r],base[y:b,x:r],opacity,scale,corner)
            region=match_rim(region,a,base,box,scale)
        else:
            region=single(a,box,opacity,corner)
        out[y:b,x:r]=region
    return out


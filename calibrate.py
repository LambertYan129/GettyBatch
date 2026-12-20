"""Photometric calibration from aligned, independent watermark observations."""
from pathlib import Path
from restore import np,cv2,luminance,blur,byte

def estimate(samples):
    # Estimate the clean-background coefficient and gray offset per observation.
    # Estimate the white overprint with a local prediction through the text.
    masks=[];fields=[];stats=[];corrections=[]
    for a,l in samples:
        y,u=luminance(a),luminance(l)
        h,w=y.shape
        s=h/147
        c=l-u[:,:,None]
        v=a-y[:,:,None]
        rough=(y-u*.5>66)|(y>188)
        support=1.-cv2.dilate(rough.astype('f'),np.ones((3,3),np.uint8))
        sigma=4.3*s
        den=blur(support,sigma)
        g=blur(support*y,sigma)/np.maximum(.01,blur(support*(u+100),sigma))
        g=np.where(den>.02,g,.46)
        predicted=np.minimum(189,g*(u+100))
        m=np.clip((y-predicted)/(255-predicted),0,1)
        masks.append(m)
        fields.append(g)
        # Estimate how transmission varies with local achromatic attenuation,
        # using the two independent colour differences in well-saturated areas.
        dc=blur((c*c).sum(2),sigma)
        ratio=blur((c*v).sum(2),sigma)/np.maximum(1,dc)
        stable=(dc>1800)&(den>.975)&(blur((u-blur(u,1.3*s))**2,sigma)<9)
        stats.append([g[stable],ratio[stable]])
    avg=np.median(masks,axis=0)
    r,b,x=(318,81,141) if h>100 else (159,42,81)
    avg[:b,r:]=0
    avg[b:,x:]=0
    avg[avg<.038]=0
    avg[avg>.971]=1
    # Smooth spatial prior to prevent an individual photograph leaking through.
    median=np.median(fields,0)
    prior=blur(np.clip(median,.3,.505),6*s)
    gg,ratios=map(np.concatenate,zip(*stats))
    bins=np.arange(.15,.561,.025)
    lut=[]
    for v in bins:
        t=ratios[np.abs(gg-v)<=.0125]
        fallback=min(.503,v+.01)
        lut.append((np.clip(np.median(t),fallback-.016,fallback+.016) if len(t)>200 else fallback))
    lut=np.minimum(.51,np.maximum.accumulate(lut))
    return dict(white=byte(avg*255),prior=byte(prior*400),gain=lut.astype('f'))

def calibrate(sample_sets,output):
    data={}
    for n,pairs in sample_sets:
        for key,values in estimate(pairs).items():
            data[key+str(n)]=values
    np.savez_compressed(output,**data)
    return data
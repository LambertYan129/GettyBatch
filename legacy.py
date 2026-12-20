"""Batch restoration of Getty Images translucent banner previews. See README.md."""
import argparse, os, tempfile

import base64
import csv
import sys
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image, ImageOps, ImageDraw
import cv2

ROOT = Path(os.environ.get('GETTY_DIR',Path(__file__).resolve().parent))
if sys.stdout and hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(errors='replace')
TEMPLATE = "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"
EXT = {'.webp','.jpg','.jpeg','.png','.bmp','.tiff','.tif'}
def scaled(im,w,h):
    return cv2.resize(im,(w,h),interpolation=cv2.INTER_AREA if w<im.shape[1] else cv2.INTER_LINEAR)

def find_logo(gray):
    H,W=gray.shape
    # Search the whole photo at several scales using the white lettering only.
    factor=min(1.,1280/max(H,W))
    sm=scaled(gray,round(W*factor),round(H*factor))
    ref=cv2.imdecode(np.frombuffer(base64.b64decode(TEMPLATE),np.uint8),0)
    white=np.clip((sm.astype('float32')-153)*2.5,0,255).astype('uint8')
    def match(w):
        h=round(w*ref.shape[0]/ref.shape[1])
        if w>sm.shape[1] or h>sm.shape[0] or h<5:return (0,0,0,0)
        result=cv2.matchTemplate(white,scaled(ref,w,h),cv2.TM_CCOEFF_NORMED)
        _,score,_,(x,y)=cv2.minMaxLoc(result)
        return score,x,y,w
    best=max(match(int(w)) for w in np.geomspace(42,min(500,sm.shape[1]*.76),40))
    w=best[3]
    if w:
        best=max([best]+[match(i) for i in range(max(32,int(w*.955)),int(w*1.046)+1)])
    score,x,y,w=best
    return score,x/factor,y/factor,w/factor/294

def refine(g,box,scale):
    H,W=g.shape
    x,y,r,b=box
    def edge(arr,c,lo,hi):
        n=len(arr)
        if c<=2*scale:return 0
        if c>=n-2*scale:return n
        k=max(2,round(6*scale))
        a,z=max(1,c-k),min(n-1,c+k)
        if a>z:return c
        strip=arr[a-1:z+1,max(0,lo):hi].astype('float32')
        strength=np.abs(np.diff(strip,axis=0)).mean(1)
        return a+int(strength.argmax()) if strength.max()>10 else c
    return (edge(g.T,x,y,b),edge(g,y,x,r),edge(g.T,r,y,b),edge(g,b,x,r))

def detect(g):
    H,W=g.shape
    score,l,t,s=find_logo(g)
    boxes=[]
    if score<.53:return score,boxes
    x,y=l-21*s,t-24*s
    if min(x,y)<-8*s or y+147*s>H+5*s:return score,boxes
    r=x+820*s
    if abs(r-W)<15*s:r=W
    box=(max(0,round(x)),max(0,round(y)),min(W,round(r)),min(H,round(y+147*s)))
    boxes.append(refine(g,box,s) if not boxes else box)
    # Separate optional ID label near bottom left. Require digit-like bright strokes.
    if x>0 and abs(r-W)<15*s: s=(W-boxes[0][0])/820
    if H>65*s and W>208*s:
        tile=scaled(g[H-round(62*s):,:round(204*s)],204,62)
        binary=(tile>190).astype('uint8')
        cnt,stats=cv2.connectedComponentsWithStats(binary)[0:3:2]
        digits=[(x,y,w,h) for x,y,w,h,n in stats[1:] if 18<x<181 and 6<=y<=18 and 2<=w<=18 and 12<=h<=25]
        if len(digits)>=5:
            box=(0,H-round(57*s),round(190*s),H-round(28*s))
            boxes.append(refine(g,box,s) if not boxes else box)
    return score,boxes


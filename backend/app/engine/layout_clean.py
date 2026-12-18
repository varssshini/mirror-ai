"""Colour-aware, word-local inpainting for scanned layout regions.
No rectangular whiteouts: only high-contrast glyph pixels are changed.
"""
import cv2
import numpy as np

def erase_words(out, original, words, protected, scale, cell=None):
    H,W=original.shape[:2]
    for box in words:
        x,y,r,b=box; pad=.7
        if cell:
            x,y,r,b=max(x-pad,cell[0]+.25),max(y-pad,cell[1]+.25),min(r+pad,cell[2]-.25),min(b+pad,cell[3]-.25)
        else:x,y,r,b=x-pad,y-pad,r+pad,b+pad
        X,Y,R,B=max(0,int(x*scale)),max(0,int(y*scale)),min(W,int(np.ceil(r*scale))),min(H,int(np.ceil(b*scale)))
        if R<=X or B<=Y:continue
        m=5; l,t,u,v=max(0,X-m),max(0,Y-m),min(W,R+m),min(H,B+m)
        patch=original[t:v,l:u]; core=original[Y:B,X:R]
        # Estimate local background using the dominant quantised colour, not a white assumption.
        # Handles both dark text on light fills and white text on dark fills.
        px=core.reshape(-1,3); q=(px.astype(np.int32)//16); bins=q[:,0]*256+q[:,1]*16+q[:,2]
        mode=np.bincount(bins,minlength=4096).argmax(); bg=np.median(px[bins==mode],axis=0)
        dist=np.linalg.norm(patch.astype(np.float32)-bg,axis=2)
        mask=np.zeros(patch.shape[:2],np.uint8)
        local=dist[Y-t:B-t,X-l:R-l];mask[Y-t:B-t,X-l:R-l]=(local>32).astype(np.uint8)*255
        mask=cv2.dilate(mask,np.ones((3,3),np.uint8)); region=np.zeros_like(mask);region[Y-t:B-t,X-l:R-l]=255
        mask=cv2.bitwise_and(mask,region);mask[protected[t:v,l:u]>0]=0
        if mask.any():out[t:v,l:u]=cv2.inpaint(out[t:v,l:u],mask,3,cv2.INPAINT_TELEA)

"""Verify visually ambiguous CJK punctuation against nearby printed glyphs."""
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .text_recovery import candidates, fit_font, probe_font


MARKS = re.compile(r'[一—]+|[|「]')
HAN = re.compile(r'[\u4e00-\u9fff]')
CJK_FONTS = {'msyh.ttc','msyhbd.ttc','simsun.ttc','simhei.ttf','deng.ttf'}
LOCAL_FONTS = {'msyh.ttc','msyhbd.ttc','arial.ttf','arialbd.ttf'}
LOCAL_MARKS = {'|':'｜', ':':'：', '+':'＋', '一':'—', '「':'｜'}


@dataclass(frozen=True)
class Mark:
    start: int
    end: int
    alternatives: tuple[str, ...]


def marks(text):
    eligible=[]
    for match in MARKS.finditer(text):
        current=match[0]
        start,end=match.span()
        context=text[max(0,start-4):start]+text[end:end+4]
        if len(HAN.findall(context))<3 or start<1 or end>=len(text):
            continue
        if current in ('|','「'):
            alternatives=('｜',) if current!='「' or '」' not in text else ()
        elif '一' in current:
            alternatives=('—'*len(current),)
            if '—' in current:
                alternatives+=('—'*(len(current)-1),)
        else:
            alternatives=()
        if alternatives:
            eligible.append(Mark(start,end,(current,*alternatives)))
    return eligible


def substitute(text,spots,choices):
    for spot,choice in reversed(list(zip(spots,choices,strict=True))):
        text=text[:spot.start]+choice+text[spot.end:]
    return text


def mask_for(text,font,stroke,sx,sy):
    l,t,r,b=font.getbbox(text,anchor='ls',stroke_width=stroke)
    image=Image.new('L',(max(1,r-l+8),max(1,b-t+8)))
    ImageDraw.Draw(image).text((4-l,4-t),text,fill=255,font=font,anchor='ls',stroke_width=stroke)
    box=image.getbbox()
    if box is None:
        return None,0
    ink=image.crop(box)
    resized=ink.resize((max(1,round(ink.width*sx)),max(1,round(ink.height*sy))),
                       Image.Resampling.LANCZOS)
    return np.where(np.asarray(resized)>102,255,0).astype(np.uint8),round((box[0]+l-4)*sx)


def best_match(region,template):
    if template is None or np.any(np.array(region.shape)<template.shape):
        return 0.
    values=cv2.matchTemplate(region,template,cv2.TM_CCOEFF_NORMED)
    return float(values.max())


def reading_mask(rgb,alpha,background):
    """Use visible ink for reading while keeping the removal mask unchanged."""
    if min(background)<225:
        return alpha
    dark=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)<153
    owned=alpha>0
    if np.count_nonzero(dark&owned)<.55*np.count_nonzero(dark|owned):
        return alpha
    return dark.astype(np.uint8)*255


def correct_printed(text,rgb,alpha,background,fit):
    if not 12<=len(text)<=100 or alpha.shape[0]<14:
        return text,fit
    small_context=any(character in LOCAL_MARKS for character in text)
    use_global=15<=len(text) and 1<=len(marks(text))<=4
    if not (small_context or use_global):
        return text,fit
    evidence=reading_mask(rgb,alpha,background)
    separate=evidence is not alpha and not np.array_equal(evidence,alpha)
    amended=text
    if use_global:
        amended,measured=correct(text,evidence,fit_font(text,evidence) if separate else fit)
        if amended==text and separate:
            amended,measured=correct(text,alpha,fit)
        if amended!=text:
            fit=fit_font(amended,alpha) if separate else measured
    refined=correct_fragments(amended,evidence)
    return (refined,fit_font(refined,alpha)) if refined!=amended else (amended,fit)


def fragment_scores(text,alpha,index,alternative,neighbors,faces):
    start=max(0,index-neighbors)
    stop=min(len(text),index+neighbors+1)
    prefix=text[start:index]
    suffix=text[index+1:stop]
    character=text[index]
    original=prefix+character+suffix
    amended=prefix+alternative+suffix
    height,width=alpha.shape
    pad=round(height*.15)
    best=[(0.,0.),(0.,0.)]
    cjk=any(ord(c)>255 for c in original)
    for path,face_index,_ in faces:
        if cjk and Path(path).name.lower().startswith('arial'):
            continue
        font=probe_font(path,face_index)
        if bytes(font.getmask(alternative))==bytes(font.getmask('\uffff')):
            continue
        _,top,_,bottom=font.getbbox(original,anchor='ls')
        reference_scale=height/max(1,bottom-top)
        guess=round(width*font.getlength(text[:start])/max(1,font.getlength(text)))
        left=max(0,guess-4*height)
        right=min(width,guess+13*height)
        region=np.pad(alpha[:,left:right],((pad,pad),(pad,pad)))
        for y_ratio in (.82,.90,.98,1.,1.06,1.14):
            sy=reference_scale*y_ratio
            for x_ratio in (.89,.97,1.,1.05,1.13):
                sx=sy*x_ratio
                for variant,fragment in enumerate((original,amended)):
                    glyph,overhang=mask_for(fragment,font,0,sx,sy)
                    if glyph is None or any(a<b for a,b in zip(region.shape,glyph.shape)):
                        continue
                    corr=cv2.matchTemplate(region,glyph,cv2.TM_CCOEFF_NORMED)
                    _,score,_,peak=cv2.minMaxLoc(corr)
                    if score>best[variant][0]:
                        middle=(font.getlength(prefix)+font.getlength(fragment[len(prefix)])*.5)*sx
                        best[variant]=(score,left+peak[0]-pad-overhang+middle)
    return best


def correct_fragments(text,alpha):
    """Check both local scales before changing adjacent printed punctuation."""
    if not 12<=len(text)<=100 or alpha.shape[0]<14:
        return text
    spots=[(i,LOCAL_MARKS[char]) for i,char in enumerate(text) if char in LOCAL_MARKS
           and 2<=i<len(text)-2 and (char!='「' or '」' not in text)
           and not (text[i-1].isspace() or text[i+1].isspace())]
    if not spots or len(spots)>8:
        return text
    faces=[face for face in candidates() if face[1]==0 and Path(face[0]).name.lower() in LOCAL_FONTS]
    output=list(text)
    for index,alternative in spots:
        (old,_),(new,center)=fragment_scores(text,alpha,index,alternative,4,faces)
        if new<.59 or new-old<.075:
            continue
        (old,_),(new,close_center)=fragment_scores(text,alpha,index,alternative,2,faces)
        if new>=.65 and new-old>=.075 and abs(center-close_center)<=max(3,alpha.shape[0]*.18):
            output[index]=alternative
    return ''.join(output)


def local_evidence(text,alpha,proposal,spot,replacement,offset,fit):
    """Re-register the amended and original glyph with identical anchors and scale."""
    font=probe_font(fit['file'],fit['index'])
    stroke=fit['synthetic_stroke']
    sx=fit['pixel_size']/100
    sy=sx/fit['width_ratio']
    left=text[max(0,spot.start-3):spot.start]
    right=text[spot.end:spot.end+3]
    if not left.strip() or not right.strip():
        return False
    new,overhang=mask_for(left+replacement+right,font,stroke,sx,sy)
    old,_=mask_for(left+text[spot.start:spot.end]+right,font,stroke,sx,sy)
    if new is None or old is None:
        return False
    start=spot.start+offset-len(left)
    approximate=round(font.getlength(proposal[:start])*sx)+overhang
    search=max(6,round(fit['pixel_size']*.8))
    pad=round(fit['pixel_size']*.25)
    x0=max(0,approximate-search)
    x1=min(alpha.shape[1],approximate+max(new.shape[1],old.shape[1])+search)
    region=np.pad(alpha[:,x0:x1],((pad,pad),(pad,pad)))
    if region.shape[1]<=pad*2:
        return False
    new_score=best_match(region,new)
    old_score=best_match(region,old)
    return new_score>=.64 and new_score-old_score>=.09


def correct(text,alpha,fit):
    """Change as few characters as the printed local context can substantiate."""
    if not 15<=len(text)<=100 or alpha.shape[0]<14:
        return text,fit
    spots=marks(text)
    if not 1<=len(spots)<=4:
        return text,fit
    fonts=[face for face in candidates() if face[1]==0 and Path(face[0]).name.lower() in CJK_FONTS]
    if fit and fit['score']>=.55:
        known=(fit['file'],fit['index'],fit['font'])
        fonts=list(dict.fromkeys((known,*fonts)))
    if not fonts:
        return text,fit
    base=fit or fit_font(text,alpha,fonts)
    base_score=base['score'] if base else 0.
    best_score=max(.44,base_score+.026)
    best=None
    current=tuple(spot.alternatives[0] for spot in spots)
    for choices in product(*(spot.alternatives for spot in spots)):
        if choices==current:
            continue
        proposal=substitute(text,spots,choices)
        result=fit_font(proposal,alpha,fonts)
        if result and result['score']>best_score:
            best_score=result['score']
            best=(proposal,result,choices)
    if best is None:
        return text,fit
    proposal,result,choices=best
    accepted=[]
    offset=0
    for spot,replacement,original in zip(spots,choices,current,strict=True):
        if replacement!=original and local_evidence(text,alpha,proposal,spot,replacement,offset,result):
            accepted.append(replacement)
        else:
            accepted.append(original)
        offset+=len(replacement)-len(original)
    amended=substitute(text,spots,accepted)
    if amended==text:
        return text,fit
    if tuple(accepted)==choices:
        return amended,result
    amended_fit=fit_font(amended,alpha,fonts)
    if amended_fit and amended_fit['score']>base_score:
        return amended,amended_fit
    return text,fit

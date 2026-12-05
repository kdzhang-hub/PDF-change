"""Verify isolated lookalike characters against the text line's own scale."""
from functools import lru_cache
from bisect import bisect_left
import os
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image,ImageFont


CONFUSABLE={char:group for group in ('0oO','1Il') for char in group}
TOKEN=re.compile(r'[A-Za-z0-9@._+\-]+')
FONT_NAMES=('msyh.ttc','msyhbd.ttc','arial.ttf','arialbd.ttf','times.ttf','calibri.ttf')


@lru_cache(maxsize=1)
def faces():
    folder=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    return tuple(str(folder/name) for name in FONT_NAMES if (folder/name).is_file())


@lru_cache(maxsize=12)
def font(path):
    return ImageFont.truetype(path,64)


@lru_cache(maxsize=640)
def template(path,char):
    ink=font(path).getmask(char,mode='L')
    image=Image.frombytes('L',ink.size,bytes(ink))
    glyph=np.asarray(image.crop(image.getbbox()))
    return np.asarray(glyph.shape),cv2.resize(glyph,(24,32))>102


def similarity(first,second):
    return (first&second).sum()/max(1,(first|second).sum())


def anchored_scores(text,glyphs,index,anchors,group):
    """Estimate natural glyph size from nearby unambiguous letters and digits."""
    results=[]
    for face in faces():
        try:
            references=[template(face,text[j]) for j in anchors]
            ratios=np.array([glyphs[j][0]/measure[0] for j,measure in zip(anchors,references)])
            scale=np.median(ratios,axis=0)
            dispersion=np.median(np.abs(np.log(ratios/scale)))
            support=np.mean([similarity(glyphs[j][1],measure[1]) for j,measure in zip(anchors,references)])-dispersion
            if support<.55 or dispersion>.14:
                continue
            observed,actual=glyphs[index]
            scores={}
            for char in group:
                expected,mask=template(face,char)
                height,width=np.abs(np.log(observed/(expected*scale)))
                scores[char]=similarity(mask,actual)-1.4*height-.7*width
            results.append((support,scores))
        except (OSError,ValueError):
            continue
    return results


def column_intervals(ink):
    changes=np.diff(np.r_[False,ink.any(axis=0),False].astype(np.int8))
    return list(zip(np.flatnonzero(changes==1),np.flatnonzero(changes==-1)))


def restore_label_separator(text,rgb,background):
    """Recover one missed inline pipe from a short, evenly set Han label."""
    if min(background)<225 or not re.fullmatch(r'[\u4e00-\u9fff]{4,14}',text):
        return text
    ink=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)<175
    intervals=column_intervals(ink)
    if len(intervals)!=len(text)+1:
        return text
    bounds=[]
    for left,right in intervals:
        rows=np.flatnonzero(ink[:,left:right].any(axis=1))
        bounds.append((rows[0],rows[-1]+1))
    heights=np.array([bottom-top for top,bottom in bounds])
    widths=np.array([right-left for left,right in intervals])
    height=float(np.median(heights))
    if height<14 or np.count_nonzero(widths<.5*height)!=1:
        return text
    index=int(np.argmin(widths))
    if not 2<=index<=len(intervals)-3 or not 2<=widths[index]<=.20*height:
        return text
    left,right=intervals[index]
    top,bottom=bounds[index]
    neighbors=(index-2,index-1,index+1,index+2)
    if any(not (.75*height<=widths[i]<=1.25*height and
                abs(heights[i]-height)<=.12*height) for i in neighbors):
        return text
    typical_top=np.median([bounds[i][0] for i in neighbors])
    typical_bottom=np.median([bounds[i][1] for i in neighbors])
    gaps=np.array([left-intervals[index-1][1],intervals[index+1][0]-right])
    if (np.any(gaps<.4*height) or np.any(gaps>.9*height) or np.ptp(gaps)>.22*height
            or abs(top-typical_top)>.09*height
            or not .06*height<=bottom-typical_bottom<=.25*height
            or ink[top:bottom,left:right].mean()<.90):
        return text
    colors=[]
    for i in (*neighbors,index):
        a,b=intervals[i]
        # The pipe has more antialiased edge pixels than the wider characters.
        colors.append(np.quantile(rgb[:,a:b][ink[:,a:b]],.25,axis=0))
    if np.max(np.abs(colors[-1]-np.median(colors[:-1],axis=0)))>30:
        return text
    return text[:index]+'|'+text[index:]


def correct(text,rgb,background):
    """Use only separated source glyphs. Preserve uncertain text and whitespace."""
    if min(background)<220 or not faces() or len(text)>100:
        return text
    # Assign a single source interval to each recognized character. Touching
    # glyphs, missing marks and artwork make the mapping ambiguous.
    columns_ink=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)<175
    intervals=column_intervals(columns_ink)
    indices=[i for i,c in enumerate(text) if not c.isspace()]
    compact=''.join(text[i] for i in indices)
    if len(intervals)!=len(indices) or not any(c in CONFUSABLE for c in compact):
        return text
    glyphs=[]
    for left,right in intervals:
        window=columns_ink[:,left:right]
        rows=np.flatnonzero(window.any(axis=1))
        glyph=window[rows[0]:rows[-1]+1]
        shape=np.asarray(glyph.shape)
        normalized=cv2.resize(glyph.astype(np.uint8),(24,32),interpolation=cv2.INTER_NEAREST)>0
        glyphs.append((shape,normalized))
    output=list(text)
    for match in TOKEN.finditer(text):
        if not any(c.isalpha() for c in match.group()):
            continue
        token=range(bisect_left(indices,match.start()),bisect_left(indices,match.end()))
        for index in token:
            old=compact[index]
            group=CONFUSABLE.get(old)
            if not group:
                continue
            anchors=[i for i in token if compact[i].isalnum() and compact[i] not in CONFUSABLE]
            if len(anchors)<4:
                continue
            anchors=sorted(anchors,key=lambda i:abs(i-index))[:12]
            results=anchored_scores(compact,glyphs,index,anchors,group)
            if not results:
                continue
            strongest=max(row[0] for row in results)
            credible=[scores for support,scores in results if support>=strongest-.06]
            choices={max(scores,key=scores.get) for scores in credible}
            if len(credible)<2 or len(choices)!=1:
                continue
            candidate=next(iter(choices))
            if (candidate!=old and np.mean([s[candidate] for s in credible])>=.60
                    and min(s[candidate]-s[old] for s in credible)>=.23):
                output[indices[index]]=candidate
    return ''.join(output)

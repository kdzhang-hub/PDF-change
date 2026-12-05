"""Propose native glyph advances from an Office render of an editable OCR line."""
import cv2
import numpy as np

from .models import NativeTextLayout, TextLayout
from .layout_quality import corrected_spacing


def actual_origins(lines, layer, kind='docx', wide=False):
    indices = [i for i, char in enumerate(layer.text) if not char.isspace()]
    if not 12 <= len(indices) <= 100:
        return None
    text = ''.join(layer.text[i] for i in indices)
    x, y, right, bottom = layer.source_ink_bbox
    left_tolerance=layer.font_size*(.8 if wide else .68 if kind=='pptx' else .5)
    nearby = [points for found, points in lines
              if found == text and abs(points[0,0]-x) < left_tolerance
              and y < points[0,1] < bottom + layer.font_size*.15
              and abs(points[-1,0]-right) < layer.font_size*1.5]
    if len(nearby) != 1 or np.ptp(nearby[0][:,1])>.25:
        return None
    points = nearby[0]
    if np.any(np.diff(points[:,0]) <= 0):
        return None
    return indices, points


def score_envelopes(reference, rendered, box, origins, font_size, scale, vertical=0, wide=False):
    """Correlate printed glyph cells over a small shared neighborhood."""
    x, y, right, bottom = (round(v*scale) for v in box)
    radius = round((min(10,.98*font_size) if wide else min(4.5,.46*font_size))*scale)
    top = max(0,y-scale)
    end = min(reference.shape[0],bottom+scale)
    if (radius<3 or x<radius or right+radius>=reference.shape[1] or end-top<7
            or top-vertical<0 or end-vertical>rendered.shape[0]):
        return None
    strip = reference[top:end,x-radius:right+radius]
    if strip.size == 0:
        return None
    paper = np.float32(np.median(np.r_[strip[0],strip[-1]]))
    if paper < 220 or np.mean(np.abs(np.r_[strip[0],strip[-1]]-paper)<=12)<.83:
        return None
    source = np.maximum(0, paper-reference[top:end].astype(np.float32)-10)
    office = np.maximum(0, paper-rendered[top-vertical:end-vertical].astype(np.float32)-10)
    values = np.zeros((len(origins),2*radius+1),np.float32)
    boundaries = np.r_[min(x,round(origins[0]*scale))-1,
                       np.rint(origins[1:]*scale).astype(int),right+1]
    observed = []
    for i,(left,stop) in enumerate(zip(boundaries[:-1],boundaries[1:])):
        if stop-left<3 or left-radius<0 or stop+radius>source.shape[1]:
            continue
        glyph = office[:,left:stop]
        if np.count_nonzero(glyph>35)<10:
            continue
        scores = cv2.matchTemplate(source[:,left-radius:stop+radius],glyph,cv2.TM_CCORR_NORMED)
        values[i] = np.clip(scores[0],0,1)
        observed.append(i)
    if len(observed)<.70*len(origins):
        return None
    return values, observed, radius


def best_path(scores, radius, scale, breaks=()):
    """Find an ordered set of nearby shifts and discourage single-glyph jumps."""
    x = np.arange(-radius,radius+1)
    distance = np.abs(x[:,None]-x)
    change=distance*(.1/scale)
    penalties = np.where(distance <= 2.0*scale,change,np.inf)
    flexible = np.where(distance <= 6.0*scale,change*.72,np.inf)
    states = scores[0].copy()
    steps = []
    for index,row in enumerate(scores[1:],1):
        options = states[:,None]-(flexible if index in breaks else penalties)
        previous = np.argmax(options,axis=0)
        steps.append(previous)
        states = row+options[previous,np.arange(len(row))]
    chosen = [int(states.argmax())]
    for previous in reversed(steps):
        chosen.append(int(previous[chosen[-1]]))
    return np.array(chosen[::-1])


def vertical_alignment(reference,rendered,box,scale):
    """Pick a small baseline shift using the scanned line's horizontal profile."""
    x,y,r,b=(round(v*scale) for v in box)
    top=y-scale
    end=b+scale
    radius=round(1.45*scale)
    if top<radius or end+radius>reference.shape[0] or r-x<8:
        return 0
    source=reference[top:end,x:r].astype(np.float32)
    target=rendered[top-radius:end+radius,x:r].astype(np.float32)
    paper=float(np.median(np.r_[source[0],source[-1]]))
    if paper<220:
        return 0
    profiles=[np.maximum(0,paper-image-10).sum(axis=1).reshape(-1,1) for image in (source,target)]
    scores=cv2.matchTemplate(profiles[1],profiles[0],cv2.TM_CCORR_NORMED)
    _,score,_,(_,row)=cv2.minMaxLoc(scores)
    return radius-row if score>=.82 and score-scores[radius,0]>=.025 else 0


def registered_shifts(evidence,scale,breaks=()):
    if evidence is None:
        return None
    scores,observed,radius=evidence
    chosen=best_path(scores,radius,scale,breaks)
    measured=float(scores[observed,chosen[observed]].mean())
    baseline=float(scores[observed].mean(axis=0).max())
    if measured<.64 or measured-baseline<.05:
        return None
    return (chosen-radius)/scale,baseline,measured


def estimate(reference, rendered, layer, lines, scale, kind='docx', *, wide=False):
    if layer.font_size < 7 or layer.source_ink_bbox[2]-layer.source_ink_bbox[0]<layer.font_size*8:
        return None
    matched = actual_origins(lines,layer,kind,wide)
    if matched is None:
        return None
    indices, points = matched
    marks='|｜:：+＋/／—_“”《》'
    breaks={i for i,(a,b) in enumerate(zip(indices,indices[1:]),1)
            if layer.text[a] in marks or layer.text[b] in marks or b-a>1} if wide else set()
    if wide and not breaks:
        return None
    args=(reference,rendered,layer.source_ink_bbox,points[:,0],layer.font_size,scale)
    candidate=registered_shifts(score_envelopes(*args,wide=wide),scale,breaks)
    vertical=0
    if candidate is None and (kind=='pptx' or wide):
        vertical=vertical_alignment(reference,rendered,layer.source_ink_bbox,scale)
        if vertical:
            candidate=registered_shifts(score_envelopes(*args,vertical=vertical,wide=wide),scale,breaks)
    if candidate is None:
        return None
    shifts,best_global,measured=candidate
    if np.ptp(shifts)<.6 or np.any(np.diff(points[:,0]+shifts)<.25):
        return None
    # Values apply to the previous visible character, including across a
    # natural space. Their prefix sums reproduce the measured local shifts.
    precision=100 if kind=='pptx' else 20
    spacing = corrected_spacing([round(layer.char_spacing*precision)/precision]*len(layer.text),
                                indices,np.column_stack((shifts,np.zeros_like(shifts))),precision=precision)
    positions = np.column_stack((points[:,0]+shifts-layer.x,points[:,1]+vertical/scale-layer.y))
    locations = np.interp(np.arange(len(layer.text)),indices,positions[:,0])
    native = NativeTextLayout(offset=(float(shifts[0]),vertical/scale),spacing=spacing)
    layout = TextLayout(text=layer.text,font=layer.font,font_size=layer.font_size,
                        bold=layer.bold,italic=layer.italic,char_spacing=layer.char_spacing,
                        positions=[(float(x),float(positions[0,1])) for x in locations],**{kind:native})
    return layout,best_global,measured

"""Align editable OCR text to source pixels with the local Office renderer."""
from dataclasses import dataclass
import os
import subprocess
import tempfile
from pathlib import Path

import cv2
import fitz
import numpy as np

from . import store
from .models import LayerElement


@dataclass(frozen=True)
class Proposal:
    page: int
    layer: LayerElement
    revised: LayerElement
    before: float
    after: float
    method: str
    variant: str = ''


def estimate_offset(reference,rendered,box,pixels_per_point,max_shift):
    """Use a nearby high-correlation match, measured in PDF points."""
    radius=round(1.8*pixels_per_point)
    height,width=reference.shape
    x0,y0,x1,y1=(round(value*pixels_per_point) for value in box)
    left=max(radius,x0-radius)
    top=max(radius,y0-radius)
    right=min(width-radius,x1+radius)
    bottom=min(height-radius,y1+radius)
    if bottom-top<5 or right-left<5:
        return None
    source=reference[top:bottom,left:right].astype(np.float32)
    target=rendered[top-radius:bottom+radius,left-radius:right+radius].astype(np.float32)
    ring=np.ones(source.shape,bool)
    ring[max(0,y0-top):y1-top,max(0,x0-left):x1-left]=False
    border=source[ring]
    if border.size<6:
        return None
    base=np.median(border)
    if np.mean(np.abs(border-base)<=8)<.78:
        return None
    source=np.abs(source-base)
    target=np.abs(target-np.median(target))
    source[source<8]=0
    target[target<8]=0
    if source.max()<40 or target.max()<40:
        return None
    correlation=cv2.matchTemplate(target,source,cv2.TM_CCORR_NORMED)
    before=float(correlation[radius,radius])
    y,x=np.mgrid[:correlation.shape[0],:correlation.shape[1]]
    legal=(x-radius)**2+(y-radius)**2<=(max_shift*pixels_per_point)**2
    scores=np.where(legal,correlation,-1)
    _,after,_,(x,y)=cv2.minMaxLoc(scores)
    if after<.65 or after-before<.025:
        return None
    return (radius-x)/pixels_per_point,(radius-y)/pixels_per_point,before,float(after)


def eligible(layer):
    return (layer.kind=='text' and layer.source=='local-ocr' and bool(layer.source_ink_bbox)
            and layer.visible and layer.opacity>0 and not layer.rotation
            and not layer.edited and not layer.locked and layer.text_fit=='natural'
            and not layer.text_layout and not layer.font_asset
            and not layer.stroke and not layer.text_gradient and not layer.text_shadow)


def gray(page,scale):
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csGRAY,alpha=False)
    return np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width)


def raster_pair(reference,rendered):
    if rendered.shape!=reference.shape:
        return cv2.resize(rendered,(reference.shape[1],reference.shape[0]))
    return rendered


def render(project,pages,kind,folder,export):
    folder.mkdir()
    export(project,pages,folder/f'converted.{kind}')
    result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',
        str(store.ROOT/'scripts'/'render_native_layout.ps1'),'-Folder',str(folder),'-Kind',kind],
        capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    filename='powerpoint.pdf' if kind=='pptx' else 'word-render.pdf'
    if result.returncode or not (folder/filename).is_file():
        raise RuntimeError('Office could not render the layout probe')
    return folder/filename


def confirm_gain(reference,before,after,box,scale):
    """Measure the actual Office pixels before accepting a layout change."""
    from skimage.metrics import structural_similarity
    x0,y0,x1,y1=(round(value*scale) for value in box)
    h,w=reference.shape
    area=(slice(max(0,y0-scale),min(h,y1+scale)),slice(max(0,x0-scale),min(w,x1+scale)))
    target=reference[area]
    if min(target.shape)<7:
        return None
    original=float(structural_similarity(target,before[area],data_range=255))
    revised=float(structural_similarity(target,after[area],data_range=255))
    return (original,revised) if revised-original>=.01 else None


def verify_layout(project,probes,submitted,baseline,proposals,kind,folder,export,*,refine_style=True):
    groups={}
    for proposal in proposals:
        groups.setdefault((proposal.page,proposal.variant or proposal.method),[]).append(proposal)
    trials=[]
    for (index,_),rows in groups.items():
        page=probes[index]
        trial=page.model_copy()
        revised={row.layer.id:row.revised for row in rows}
        trial.layers=[revised.get(layer.id,layer) for layer in page.layers]
        trials.append(trial)
    result=render(project,trials,kind,folder,export)
    accepted={}
    recenter={}
    with fitz.open(result) as rerendered:
        if len(rerendered)!=len(trials):
            return accepted
        for result_index,((index,_),rows) in enumerate(groups.items()):
            trial=trials[result_index]
            scale=3
            ref=gray(submitted[trial.index],scale)
            before=raster_pair(ref,gray(baseline[index],scale))
            after=raster_pair(ref,gray(rerendered[result_index],scale))
            for row in rows:
                layer_id=row.layer.id
                gain=confirm_gain(ref,before,after,row.layer.source_ink_bbox,scale)
                if gain and (layer_id not in accepted or gain[1]>accepted[layer_id][1][1]):
                    accepted[layer_id]=(row,gain)
                    recenter.pop(layer_id,None)
                    if refine_style and row.method=='word_style':
                        move=estimate_offset(ref,after,row.layer.source_ink_bbox,scale,
                                             min(1.45,row.revised.font_size*.13))
                        if move and move[3]-move[2]>=.06:
                            dx,dy,original,revised=move
                            adjusted=row.revised.model_copy(update={'x':row.revised.x+dx,'y':row.revised.y+dy})
                            recenter[layer_id]=Proposal(index,row.layer,adjusted,original,revised,row.method,
                                                        row.variant+'-position')
    if recenter:
        try:
            improved=verify_layout(project,probes,submitted,baseline,list(recenter.values()),kind,
                                   folder.with_name(folder.name+'-position'),export,refine_style=False)
        except (OSError,ValueError,RuntimeError,cv2.error,subprocess.SubprocessError):
            improved={}
        for layer_id,choice in improved.items():
            if choice[1][1]-accepted[layer_id][1][1]>=.01:
                accepted[layer_id]=choice
    return accepted


def propose_word_styles(project,probes,candidates,submitted,folder,export):
    """Measure nearby native sizes and weight before approving them on the page."""
    from .native_text_layout import native_lines
    from .raster_word_spacing import estimate
    from .word_calibration import style_candidate

    variants=[]
    work=[]
    for n,(step,bold) in enumerate(((.5,False),(.5,True),(1.,True))):
        for index,(page,targets) in enumerate(candidates):
            adjusted={l.id:style_candidate(l,step,bold) for l in targets
                      if 7.5<=l.font_size<=16 and 12<=len(l.text)<=100}
            if not adjusted:
                continue
            preview=probes[index].model_copy()
            preview.layers=[adjusted.get(l.id,l) for l in preview.layers]
            variants.append(preview)
            work.append((index,page,{l.id:l for l in targets if l.id in adjusted},adjusted,n))
    if not variants:
        return []
    result=render(project,variants,'docx',folder,export)
    proposals=[]
    with fitz.open(result) as rendered:
        if len(rendered)!=len(work):
            return []
        for reading,(index,page,original,adjusted,n) in zip(rendered,work,strict=True):
            source=submitted[page.index]
            if any(abs(r.width-page.width)>.12 or abs(r.height-page.height)>.12 for r in (source.rect,reading.rect)):
                continue
            reference=gray(source,3)
            actual=raster_pair(reference,gray(reading,3))
            lines=native_lines(reading)
            for layer_id,layer in adjusted.items():
                measured=estimate(reference,actual,layer,lines,3,'docx')
                if measured is None:
                    measured=estimate(reference,actual,layer,lines,3,'docx',wide=True)
                before=after=0.
                if measured:
                    layer.text_layout,before,after=measured
                proposals.append(Proposal(index,original[layer_id],layer,before,after,'word_style',f'font-{n}'))
    return proposals


def register(project,pages,kind,only_ids,*,spacing_only=False):
    """Refine eligible positions in place only after a successful local render."""
    candidates=[(page,[layer for layer in page.layers if layer.id in only_ids and eligible(layer)])
                for page in pages]
    if kind=='pptx' and spacing_only:
        # A uniformly sized probe must share the final deck's scale. Pages
        # with other sizes keep the ordinary centered, aspect-preserving export.
        canvas=(pages[0].width,pages[0].height) if pages else None
        candidates=[(p,layers) for p,layers in candidates if (p.width,p.height)==canvas]
    candidates=[(p,layers) for p,layers in candidates if layers and max(p.width,p.height)<=1584]
    if not candidates or os.name!='nt':
        return []
    # PPTX uses one deck size. Different input sizes render with padding.
    if kind=='pptx' and len({(p.width,p.height) for p,_ in candidates})!=1:
        return []
    root=store.project_dir(project)
    source=root/'source.pdf'
    if not source.is_file():
        return []
    if kind=='pptx':
        from .export import export_pptx as export
    else:
        from .export_docx import export_docx as export
    probes=[]
    use_spacing=kind=='docx' or spacing_only
    for page,layers in candidates:
        probe=page.model_copy(deep=False)
        if kind=='pptx' and not use_spacing:
            probe.layers=[layer.model_copy(update={'color':'#000000','opacity':1}) for layer in layers]
        probes.append(probe)
    proposals=[]
    verified={}
    try:
        with tempfile.TemporaryDirectory(prefix='layout-registration-',dir=root) as directory:
            folder=Path(directory)
            baseline=render(project,probes,kind,folder/'before',export)
            with fitz.open(source) as submitted,fitz.open(baseline) as rendered:
                if len(rendered)!=len(candidates):
                    return []
                for index,((page,layers),result) in enumerate(zip(candidates,rendered)):
                    original=submitted[page.index]
                    if any(abs(bounds.width-page.width)>.12 or abs(bounds.height-page.height)>.12
                           for bounds in (original.rect,result.rect)):
                        continue
                    scale=3
                    reference=gray(original,scale)
                    actual=raster_pair(reference,gray(result,scale))
                    if use_spacing:
                        from .native_text_layout import native_lines
                        from .raster_word_spacing import estimate as estimate_spacing
                        lines=native_lines(result)
                    for layer in layers:
                        match=None if spacing_only else estimate_offset(
                            reference,actual,layer.source_ink_bbox,scale,min(1.45,layer.font_size*.13))
                        if match:
                            dx,dy,before,after=match
                            revised=layer.model_copy(update={'x':layer.x+dx,'y':layer.y+dy})
                            proposals.append(Proposal(index,layer,revised,before,after,'position'))
                        if use_spacing:
                            measured=estimate_spacing(reference,actual,layer,lines,scale,kind)
                            if measured:
                                layout,before,after=measured
                                revised=layer.model_copy(update={'text_layout':layout})
                                proposals.append(Proposal(index,layer,revised,before,after,'glyph_spacing'))
                        if kind=='docx':
                            measured=estimate_spacing(reference,actual,layer,lines,scale,kind,wide=True)
                            if measured:
                                layout,before,after=measured
                                revised=layer.model_copy(update={'text_layout':layout})
                                proposals.append(Proposal(index,layer,revised,before,after,'glyph_spacing','nearby-spacing'))
                ordinary=list(proposals)
                if kind=='docx':
                    try:
                        proposals.extend(propose_word_styles(project,probes,candidates,submitted,folder/'style',export))
                    except (OSError,ValueError,RuntimeError,cv2.error,subprocess.SubprocessError):
                        pass
                if use_spacing and proposals:
                    try:
                        verified=verify_layout(project,probes,submitted,rendered,proposals,kind,folder/'after',export)
                    except (OSError,ValueError,RuntimeError,cv2.error,subprocess.SubprocessError):
                        if proposals==ordinary or not ordinary:
                            raise
                        verified=verify_layout(project,probes,submitted,rendered,ordinary,kind,folder/'ordinary',export)
    except (OSError,ValueError,RuntimeError,cv2.error,subprocess.SubprocessError):
        return []
    measurements=[]
    selected=verified.values() if use_spacing else [(proposal,None) for proposal in proposals]
    for row,gain in selected:
        layer=row.layer
        dx=row.revised.x-layer.x
        dy=row.revised.y-layer.y
        spacing=row.revised.text_layout is not None
        if spacing:
            shift_x,shift_y=getattr(row.revised.text_layout,kind).offset
            dx+=shift_x
            dy+=shift_y
        layer.x=row.revised.x
        layer.y=row.revised.y
        layer.font_size=row.revised.font_size
        layer.bold=row.revised.bold
        layer.char_spacing=row.revised.char_spacing
        layer.text_layout=row.revised.text_layout
        note={'word_style':'已在本机 Word 按原稿复核字号及字重',
              'glyph_spacing':'已按原图字形校准局部字距',
              'position':'已按原图字形局部匹配校准位置'}[row.method]
        if note not in layer.notes:
            layer.notes.append(note)
        measurement={'id':layer.id,'dx':dx,'dy':dy,'before':row.before,'after':row.after,'method':row.method}
        if row.variant:
            measurement['variant']=row.variant
        if gain:
            measurement['rendered_ssim_before'],measurement['rendered_ssim_after']=gain
        measurements.append(measurement)
    return measurements

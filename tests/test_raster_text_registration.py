import cv2
import json
import numpy as np
import pytest
from zipfile import ZipFile

from backend.models import LayerElement, NativeTextLayout, PageScene, TextLayout, uid
from backend.raster_text_registration import confirm_gain,eligible,estimate_offset
from backend.raster_word_spacing import estimate


def test_pixel_registration_recovers_subpoint_shift_without_rewriting_the_layer():
    reference=np.full((100,440),255,np.uint8)
    cv2.putText(reference,'Small label 103',(24,58),cv2.FONT_HERSHEY_SIMPLEX,
                .85,0,2,cv2.LINE_AA)
    ys,xs=np.where(reference<230)
    box=[xs.min()/3,ys.min()/3,(xs.max()+1)/3,(ys.max()+1)/3]
    shifted=cv2.warpAffine(reference,np.float32([[1,0,2],[0,1,-2]]),
                          (440,100),borderValue=255)
    dx,dy,before,after=estimate_offset(reference,shifted,box,3,1.45)
    assert (dx,dy)==pytest.approx((-2/3,2/3))
    assert after>.99 and after-before>.12
    assert estimate_offset(reference,reference,box,3,1.45) is None
    assert estimate_offset(reference,np.full_like(reference,255),box,3,1.45) is None
    before_ssim,after_ssim=confirm_gain(reference,shifted,reference,box,3)
    assert before_ssim<.9 and after_ssim==pytest.approx(1)
    assert confirm_gain(reference,reference,shifted,box,3) is None


def test_manual_and_decorative_ocr_text_are_not_position_calibrated():
    line=LayerElement(kind='text',name='Small label',text='Small label 103',
        x=20,y=30,width=110,height=21,source='local-ocr',source_ink_bbox=[21,32,112,46])
    assert eligible(line)
    for update in ({'edited':True},{'locked':True},{'rotation':90},
                   {'source':'pdf-native'},{'text_gradient':['#112233','#445566']}):
        assert not eligible(line.model_copy(update=update))


def test_word_spacing_recovers_local_drift_without_rewriting_characters():
    text='MixedRecord2018DataGroup'
    x=np.arange(len(text))*20+30
    baseline=59
    shifts=np.rint(np.interp(np.arange(len(text)),[0,8,16,len(text)-1],[0,-6,6,0])).astype(int)
    actual=np.full((110,530),255,np.uint8)
    reference=actual.copy()
    for character,left,shift in zip(text,x,shifts,strict=True):
        for canvas,position in ((actual,left),(reference,left+shift)):
            cv2.putText(canvas,character,(int(position),baseline),cv2.FONT_HERSHEY_SIMPLEX,.72,0,2)
    yy,xx=np.where(reference<220)
    box=[xx.min()/3,yy.min()/3,(xx.max()+1)/3,(yy.max()+1)/3]
    line=LayerElement(kind='text',name='record',text=text,x=10,y=12,width=166,height=12,
                      font_size=9,source='local-ocr',source_ink_bbox=box)
    origins=np.column_stack((x,np.full_like(x,baseline)))/3
    layout,before,after=estimate(reference,actual,line,[(text,origins)],3)
    corrected=np.r_[layout.docx.offset[0],layout.docx.offset[0]+np.cumsum(layout.docx.spacing[:-1])]
    assert layout.text==text and layout.matches(line)
    assert np.max(np.abs(corrected-shifts/3))<.5
    assert after-before>.05
    assert estimate(actual,actual,line,[(text,origins)],3) is None
    assert estimate(reference,actual,line,[(text[:-1]+'x',origins)],3) is None
    ppt,before,after=estimate(reference,actual,line,[(text,origins)],3,'pptx')
    assert ppt.pptx and ppt.docx is None and ppt.matches(line)
    assert after-before>.05
    too_high=cv2.warpAffine(actual,np.float32([[1,0,0],[0,1,-4]]),
                            (actual.shape[1],actual.shape[0]),borderValue=255)
    shifted_origins=origins-[0,4/3]
    ppt,_,_=estimate(reference,too_high,line,[(text,shifted_origins)],3,'pptx')
    assert ppt.pptx.offset[1]==pytest.approx(4/3)


def test_ppt_worker_calibrates_only_untouched_ocr_export_copies(tmp_path,monkeypatch):
    from backend import export_worker,font_calibration,raster_text_registration,store

    monkeypatch.setattr(store,'DATA',tmp_path)
    monkeypatch.setattr(font_calibration,'available',lambda:True)
    project=uid()
    token=uid()
    store.project_dir(project).mkdir()
    line=LayerElement(kind='text',name='OCR',text='扫描内容',x=10,y=20,width=110,height=20,
                      font_size=10,source='local-ocr',source_ink_bbox=[11,21,85,31])
    manual=line.model_copy(update={'id':uid(),'edited':True,'y':44})
    page=PageScene(index=0,width=220,height=140,original='test',status='ready',layers=[line,manual])
    snapshot,output=export_worker.paths(project,token)
    original=json.dumps([page.model_dump()])
    snapshot.write_text(original,'utf-8')

    def verified(pid,pages,kind,only_ids,*,spacing_only):
        assert pid==project and kind=='pptx' and only_ids=={line.id} and spacing_only
        layer=pages[0].layers[0]
        layer.text_layout=TextLayout(text=layer.text,font=layer.font,font_size=layer.font_size,
                                     positions=[(i*10,10) for i in range(4)],pptx=NativeTextLayout(
                                         offset=(.2,0),spacing=[0,.15,0,0]))
        return [{'id':layer.id,'method':'glyph_spacing'}]

    monkeypatch.setattr(raster_text_registration,'register',verified)
    assert export_worker.build(project,token)==output
    assert snapshot.read_text('utf-8')==original
    with ZipFile(output) as exported:
        xml=exported.read('ppt/slides/slide1.xml').decode()
    assert xml.count('spc="15"')==1
    assert json.loads(output.with_suffix('.report.json').read_text('utf-8'))['raster_registration'][0]['id']==line.id

import numpy as np
from backend.models import LayerElement
from backend.raster import ocr_foreground,restore_ocr_text


def fixture():
    pixels=np.full((52,170,3),255,np.uint8)
    label=np.zeros((52,170),bool);value=label.copy()
    for x in (10,35):
        label[14:40,x:x+4]=True;label[14:19,x:x+18]=True
    label[20:23,60:63]=True;label[32:35,60:63]=True
    for x in (80,105,130):
        value[14:40,x:x+4]=True;value[14:19,x:x+18]=True
    pixels[label]=[20,80,160];pixels[value]=20
    return pixels,label,value


def test_mixed_label_and_value_bounds_include_both_colours():
    pixels,label,value=fixture()
    ink,color,mixed=ocr_foreground(pixels,np.array([255,255,255]))
    assert mixed and ink[label|value].all()
    assert np.array_equal(ink,label|value)


def test_colour_extension_does_not_collect_thin_decorations_or_gradient():
    pixels,label,value=fixture();pixels[:3]=[200,10,20]
    ink,_,_=ocr_foreground(pixels,np.array([255,255,255]))
    assert ink[label|value].all() and not ink[:3].any()
    pixels=np.zeros((50,140,3),np.uint8)
    pixels[:,:,1]=np.linspace(35,110,140).astype(np.uint8);pixels[:,:,2]=100
    glyph=np.zeros((50,140),bool);glyph[12:38,25:33]=True;glyph[12:38,85:93]=True
    glyph[12:20,25:93]=True;pixels[glyph]=255
    ink,_,mixed=ocr_foreground(pixels,np.array([0,35,100]))
    assert np.array_equal(ink,glyph) and not mixed


def test_moveable_line_clears_all_colours_without_character_fragments(monkeypatch):
    from backend import text_recovery
    monkeypatch.setattr(text_recovery,'fit_font',lambda *a:None)
    pixels,label,value=fixture();rgba=np.dstack([pixels,np.full(pixels.shape[:2],255,np.uint8)])
    layer=LayerElement(kind='image',name='line',x=0,y=0,width=170,height=52)
    record=('LABEL123',.99,np.array([[4,8],[158,8],[158,45],[4,45]],np.int32))
    clean,texts,_,changed=restore_ocr_text(layer,rgba,[record])
    assert changed and len(texts)==1 and texts[0].text=='LABEL123'
    assert np.all(clean[label|value,:3]==255)
    assert texts[0].source_ink_bbox==[10,14,148,40]
    assert any('多色' in note for note in texts[0].notes)


def test_detached_wide_label_stroke_is_kept_but_separate_rule_is_not():
    pixels,label,value=fixture()
    pixels[9:11,10:28]=[20,80,160]
    pixels[3:5,0:170]=[20,80,160]
    pixels[24:45,55:66]=[20,80,160]
    ink,_,mixed=ocr_foreground(pixels,np.array([255,255,255]))
    assert mixed and ink[9:11,10:28].all()
    assert ink[36:45,55:66].all()
    assert not ink[3:5].any()

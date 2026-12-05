import numpy as np
from PIL import Image,ImageDraw,ImageFont
import pytest

from backend.models import LayerElement
from backend.ocr_latin_glyphs import correct,faces,restore_label_separator
from backend.raster import restore_ocr_text


def label_pixels():
    pixels=np.full((48,139,3),255,np.uint8)
    for x in (4,31,83,110):
        pixels[8:34,x:x+23]=26
        pixels[11:31,x+3:x+19]=255
    return pixels


def test_inline_label_separator_stays_in_the_editable_line():
    text='学校专业'
    pixels=label_pixels()
    pixels[8:38,66:70]=26
    assert restore_label_separator(text,pixels,[255]*3)=='学校|专业'
    assert restore_label_separator('学校|专业',pixels,[255]*3)=='学校|专业'


def test_label_separator_checks_beyond_tight_ocr_height(monkeypatch):
    from backend import text_recovery
    monkeypatch.setattr(text_recovery,'fit_font',lambda *args:None)
    pixels=label_pixels()
    pixels[8:38,66:70]=26
    assert restore_label_separator('学校专业',pixels[7:34],[255]*3)=='学校专业'
    rgba=np.dstack((pixels,np.full(pixels.shape[:2],255,np.uint8)))
    layer=LayerElement(kind='image',name='label',x=0,y=0,width=139,height=48)
    record=('学校专业',.99,np.array([[3,7],[134,7],[134,34],[3,34]],np.int32))
    _,texts,_,_=restore_ocr_text(layer,rgba,[record])
    assert [item.text for item in texts]==['学校|专业']


@pytest.mark.parametrize('top,bottom,color',[
    (2,46,(26,26,26)),
    (8,38,(25,75,165)),
    (16,38,(26,26,26)),
])
def test_separate_decoration_has_no_separator_vote(top,bottom,color):
    text='学校专业'
    pixels=label_pixels()
    pixels[top:bottom,66:70]=color
    assert restore_label_separator(text,pixels,[255]*3)==text


@pytest.mark.skipif(len(faces())<2,reason='Installed font comparisons unavailable')
def test_character_correction_uses_glyph_evidence_and_preserves_intact_serials():
    path=next((path for path in faces() if path.lower().endswith('arial.ttf')),faces()[0])
    face=ImageFont.truetype(path,48)
    def glyphs(value):
        image=Image.new('RGB',(890,80),'white')
        draw=ImageDraw.Draw(image)
        x=4
        for char in value:
            draw.text((x,10),char,font=face,fill='black')
            x+=face.getlength(char)+2
        return np.asarray(image)
    rgb=glyphs('example90@sample0.dev')
    assert correct('example90@sample0.dev',rgb,[255]*3)=='example90@sample0.dev'
    with_letter=glyphs('example90@sampleo.dev')
    assert correct('example90@sample0.dev',with_letter,[255]*3)=='example90@sampleo.dev'
    assert correct('example90@sample0.dev',with_letter,[0]*3)=='example90@sample0.dev'
    # A touching stroke makes the per-character assignment unreliable.
    touching=with_letter.copy()
    touching[39,8:558]=0
    assert correct('example90@sample0.dev',touching,[255]*3)=='example90@sample0.dev'

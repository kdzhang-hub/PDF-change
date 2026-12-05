import zipfile
import numpy as np,pytest
from lxml import etree as E
from backend import store
from backend.models import LayerElement,PageScene,PathCommand
from backend.export import export_pptx
from backend.export_docx import export_docx
from backend.backdrop_matte import native_background
from backend.export import shape_gradient_stops


def shape(**kwargs):
    return LayerElement(kind='path',name='native background',x=10,y=15,width=200,height=100,
        path=[PathCommand(op='M',points=[0,0]),PathCommand(op='L',points=[200,0]),PathCommand(op='L',points=[200,100]),PathCommand(op='L',points=[0,100]),PathCommand(op='Z',points=[])],**kwargs)


@pytest.mark.parametrize('kwargs',[{'fill_gradient':['#fff']},{'fill_gradient':['#ff0000']},
    {'fill_gradient':['#ff0000','#0000ff'],'fill_gradient_positions':[0]},
    {'fill_gradient':['#ff0000','#0000ff'],'fill_gradient_positions':[.8,.2]},
    {'fill_gradient':['#ff0000','#0000ff'],'fill_gradient_positions':[-.1,1]},
    {'fill_gradient_angle':361}])
def test_invalid_colour_stops_cannot_enter_scene(kwargs):
    with pytest.raises(ValueError):shape(**kwargs)


def test_image_cannot_carry_a_native_shape_fill():
    with pytest.raises(ValueError):LayerElement(kind='image',name='photo',x=0,y=0,width=100,height=100,fill_gradient=['#ff0000','#0000ff'])


def test_two_stop_format_adapter_preserves_scene_and_colour_hold_interval():
    layer=shape(fill_gradient=['#000000','#ffffff'],fill_gradient_positions=[.2,.8]);before=layer.model_dump()
    samples=shape_gradient_stops(layer)
    assert [round(p,5) for p,c in samples]==[.2,.35,.5,.65,.8]
    assert [c for p,c in samples]==['#000000','#404040','#808080','#bfbfbf','#ffffff']
    assert layer.model_dump()==before


def test_native_fill_keeps_nonuniform_stops_angle_alpha_and_word_aspect(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'data');store.init();project=store.create('shape-gradient')
    layer=shape(fill_gradient=['#ff0000','#00ff00','#0000ff'],fill_gradient_positions=[0,.25,1],fill_gradient_angle=45,opacity=.5,fill_opacity=.6)
    page=PageScene(index=0,width=300,height=200,original='fixture',status='ready',layers=[layer])
    export_pptx(project,[page],tmp_path/'gradient.pptx');export_docx(project,[page],tmp_path/'gradient.docx')
    with zipfile.ZipFile(tmp_path/'gradient.pptx') as z:
        xml=E.fromstring(z.read('ppt/slides/slide1.xml'));ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        assert xml.xpath('//a:gradFill/a:gsLst/a:gs/@pos',namespaces=ns)==['0','25000','100000']
        assert xml.xpath('//a:gradFill/a:gsLst/a:gs/a:srgbClr/a:alpha/@val',namespaces=ns)==['30000']*3
        assert xml.xpath('//a:gradFill/a:lin/@ang',namespaces=ns)==['2700000']
        assert not [n for n in z.namelist() if n.startswith('ppt/media/')]
    with zipfile.ZipFile(tmp_path/'gradient.docx') as z:
        xml=E.fromstring(z.read('word/document.xml'));ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        assert xml.xpath('//a:gradFill/a:gsLst/a:gs/@pos',namespaces=ns)==['0','25000','100000']
        assert xml.xpath('//a:gradFill/a:lin/@ang',namespaces=ns)==['2700000']
        assert xml.xpath('//a:gradFill/a:gsLst/a:gs/a:srgbClr/a:alpha/@val',namespaces=ns)==['30000']*3
        assert xml.find('.//{urn:schemas-microsoft-com:vml}shape') is None
        assert not [n for n in z.namelist() if n.startswith('word/media/')]


def test_smooth_backdrop_native_fit_cannot_encode_foreground_or_texture():
    y,x=np.mgrid[:120,:90];rgb=np.stack([10+x*0,80+y*.3,150+y*.2],-1)
    image=np.dstack([np.uint8(np.round(rgb)),np.full((120,90),255,np.uint8)])
    fitted=native_background(image);assert fitted and fitted['max_pixel_error']<=2 and fitted['angle']==90
    actual=np.array([[int(c[i:i+2],16) for i in (1,3,5)] for c in fitted['colors']]);p=(np.arange(120)+.5)/120
    assert np.max(np.abs(image[:,:,:3]-(actual[0]*(1-p[:,None,None])+actual[1]*p[:,None,None])))<=2
    changed=image.copy();changed[30:100,30:60,:3]=255;assert native_background(changed) is None
    changed=image.copy();changed[0,0,3]=0;assert native_background(changed) is None
    changed=image.copy();changed[:,40:,:3]=[5,5,5];assert native_background(changed) is None

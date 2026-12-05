from collections import Counter
import io

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import jobs,store
from backend.app import app
from backend.flat_layout import restore
from backend.models import LayerElement,PageScene
from backend.raster import read_image,save_image


@pytest.mark.parametrize('angle',[0,90])
def test_visible_page_margins_recover_a_movable_gradient_and_clean_decorations(tmp_path,monkeypatch,angle):
    monkeypatch.setattr(store,'DATA',tmp_path/'data')
    store.init()
    project=store.create('gradient page')
    h,w=540,420
    values=(np.arange(w)+.5)/w if angle==0 else (np.arange(h)+.5)/h
    start=np.array([239,248,252])
    end=np.array([190,218,242])
    shades=np.rint(start+values[:,None]*(end-start)).astype(np.uint8)
    base=np.broadcast_to(shades[None,:,:] if angle==0 else shades[:,None,:],(h,w,3))
    rgb=base.copy()
    blue=(37,62,112)
    cv2.fillPoly(rgb,[np.array([[44,150],[406,150],[406,155],[135,155],[126,172],[44,172]])],blue)
    cv2.fillPoly(rgb,[np.array([[20,240],[26,246],[20,252],[14,246]])],(0,0,0))
    patch=rgb[40:142,300:376]
    patch[:]=(45,79,143)
    patch[12:88,16:62]=(222,175,88)
    badge=rgb[192:216,18:42]
    badge[:]=blue
    badge[7:17,7:17]=(255,255,255)
    rgb[313:405,148:151]=(101,91,88)  # Unsupported object stays available for manual correction.
    original=np.dstack([rgb,np.full((h,w),255,np.uint8)])
    layer=LayerElement(kind='image',name='gradient',width=w,height=h,x=0,y=0,source='image-input')
    parts=restore(project,layer,original)
    found=parts[0]
    assert found.fill_gradient==['#eff8fc','#bedaf2']
    assert found.fill_gradient_angle==angle and found.needs_review
    assert len([p for p in parts if p.source=='local-flat-shape'])==2
    restored=next(p for p in parts if p.source=='local-flat-picture')
    icon=next(p for p in parts if p.source=='local-flat-icon')
    assert np.array_equal(read_image(project,restored.asset)[:,:,:3],patch)
    assert np.array_equal(read_image(project,icon.asset)[:,:,:3],badge)
    residual=next(p for p in parts if p.source=='local-flat-detail')
    alpha=read_image(project,residual.asset)[:,:,3]
    assert not alpha[40:142,300:376].any() and not alpha[150:173,44:407].any()
    assert not alpha[192:216,18:42].any()
    assert alpha[320,149]==255


def test_opaque_page_keeps_rectangular_photo_and_icon_whole(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'data')
    store.init()
    project=store.create('flat')
    pixels=np.full((540,420,4),255,np.uint8)
    rgb=pixels[:,:,:3].copy()
    color=(40,70,120)
    cv2.fillPoly(rgb,[np.array([[0,0],[419,0],[419,9],[250,9],[239,20],[180,20],[169,9],[0,9]])],color)
    cv2.fillPoly(rgb,[np.array([[60,200],[400,200],[400,205],[134,205],[126,225],[50,225]])],color)
    cv2.fillPoly(rgb,[np.array([[29,264],[35,270],[29,276],[23,270]])],(0,0,0))
    rgb[199:225,13:44]=color
    rgb[204:210,21:36]=240
    rgb[209:217,26:31]=240
    rng=np.random.default_rng(17)
    rgb[35:118,310:381]=rng.integers(0,180,(83,71,3),dtype=np.uint8)
    rgb[118:138,310:381]=(239,244,249)
    rgb[315:395,315:375]=[64,143,188]
    rgb[330:380,330:360]=[205,235,244]
    rgb[330,210:213]=[100,100,100]  # unidentified detail
    pixels[:,:,:3]=rgb
    original=save_image(project,pixels,'fixture')
    layer=LayerElement(kind='image',name='page',x=0,y=0,width=420,height=540,source='image-input',
        asset=original,restoration_asset=original)
    result=restore(project,layer,pixels)
    assert Counter(l.source for l in result)=={
        'local-flat-background':1,'local-flat-shape':3,'local-flat-photo':1,'local-flat-picture':1,
        'local-flat-icon':1,'local-flat-detail':1}
    assert result[0].id==layer.id and result[0].fill=='#ffffff'
    photo=next(l for l in result if l.source=='local-flat-photo')
    picture=next(l for l in result if l.source=='local-flat-picture')
    icon=next(l for l in result if l.source=='local-flat-icon')
    residual=next(l for l in result if l.source=='local-flat-detail')
    assert (photo.x,photo.y,photo.width,photo.height)==(310,35,71,103)
    assert np.array_equal(read_image(project,photo.asset),pixels[35:138,310:381])
    assert np.array_equal(read_image(project,picture.asset),pixels[315:395,315:375])
    assert icon.content_role=='logo' and np.array_equal(read_image(project,icon.asset),pixels[199:225,13:44])
    alpha=read_image(project,residual.asset)[:,:,3]
    assert alpha[330,211]==255 and alpha[35:138,310:381].max()==0
    assert alpha[315:395,315:375].max()==0
    assert alpha[199:225,13:44].max()==0 and not alpha[202,300]
    assert np.array_equal(read_image(project,original),pixels)


def test_replacement_upload_keeps_the_saved_scene_and_original_asset(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'data')
    monkeypatch.setattr(jobs,'start_pool',lambda:None)
    monkeypatch.setattr(jobs,'stop_pool',lambda:None)
    store.init()
    project=store.create('replace')
    original=save_image(project,np.full((16,8,4),255,np.uint8),'original')
    layer=LayerElement(kind='image',name='photo',x=0,y=0,width=8,height=16,asset=original)
    store.save_page(project,PageScene(index=0,width=40,height=40,original=original,layers=[layer]))
    baseline=store.get_project(project)
    buffer=io.BytesIO()
    Image.new('RGB',(22,14),'purple').save(buffer,'PNG')
    with TestClient(app) as client:
        endpoint=f'/api/projects/{project}/image-assets'
        upload=client.post(endpoint,files={'file':('new.png',buffer.getvalue(),'image/png')})
        upload.raise_for_status()
        result=upload.json()
        assert (result['width'],result['height'])==(22,14)
        assert result['asset']!=original and read_image(project,result['asset']).shape==(14,22,4)
        assert client.post(endpoint,files={'file':('bad.png',b'bad')}).status_code==400
    assert store.get_project(project)==baseline
    assert np.all(read_image(project,original)==255)

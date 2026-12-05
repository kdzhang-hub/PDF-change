from pathlib import Path

import numpy as np
import pytest

from backend.ocr_punctuation import correct, correct_fragments, mask_for, reading_mask
from backend.text_recovery import candidates, fit_font, probe_font


def test_reading_uses_source_ink_without_absorbing_background_objects():
    rgb=np.full((16,28,3),255,np.uint8)
    rgb[3:13,2:20]=20
    alpha=np.zeros(rgb.shape[:2],np.uint8)
    alpha[4:12,2:20]=255
    assert np.all(reading_mask(rgb,alpha,[255]*3)[3:13,2:20]==255)
    assert not alpha[3].any()
    assert reading_mask(rgb,alpha,[0]*3) is alpha
    rgb[:,20:]=20
    assert reading_mask(rgb,alpha,[255]*3) is alpha


@pytest.mark.parametrize('expected,ocr',[
    ('中国城市数据分析｜现场项目证据与交付记录','中国城市数据分析|现场项目证据与交付记录'),
    ('中国城市数据分析|现场项目证据与交付记录','中国城市数据分析|现场项目证据与交付记录'),
    ('这段文字介绍一个面向本地编辑的验证流程','这段文字介绍一个面向本地编辑的验证流程'),
    ('中国城市数据分析——现场项目证据与交付记录','中国城市数据分析一一现场项目证据与交付记录'),
    ('中国城市数据分析——现场项目证据与交付记录','中国城市数据分析一——现场项目证据与交付记录'),
    ('城市数据分析「现场项目证据」与完整交付记录','城市数据分析「现场项目证据」与完整交付记录'),
])
def test_punctuation_requires_matching_the_printed_neighbors(expected,ocr):
    fonts=[face for face in candidates() if Path(face[0]).name.lower()=='msyh.ttc' and face[1]==0]
    if not fonts:
        pytest.skip('Local CJK font is unavailable')
    font=probe_font(fonts[0][0],0)
    alpha,_=mask_for(expected,font,0,.34,.34)
    actual,_=correct(ocr,alpha,fit_font(ocr,alpha,fonts))
    assert actual==expected


@pytest.mark.parametrize('font_name,scale,expected,ocr',[
    ('msyh.ttc',(.33,.35),'设备维护记录｜机房巡检完成交叉核验','设备维护记录|机房巡检完成交叉核验'),
    ('msyh.ttc',(.33,.35),'设备维护记录|机房巡检完成交叉核验','设备维护记录|机房巡检完成交叉核验'),
    ('simhei.ttf',(.25,.26),'本地项目 | 版本结果及校验记录','本地项目 | 版本结果及校验记录'),
    ('msyhbd.ttc',(.25,.26),'模型训练使用一项新的材料采集流程','模型训练使用一项新的材料采集流程'),
    ('msyh.ttc',(.33,.35),'系统验证中采用AI＋离线流程回归分析','系统验证中采用AI+离线流程回归分析'),
    ('msyh.ttc',(.33,.35),'Local token:server region applied','Local token:server region applied'),
])
def test_local_marks_require_agreement_at_two_neighbor_sizes(font_name,scale,expected,ocr):
    fonts=[face for face in candidates() if Path(face[0]).name.lower()==font_name and face[1]==0]
    if not fonts:
        pytest.skip('Local test font is unavailable')
    printed,_=mask_for(expected,probe_font(fonts[0][0],0),0,*scale)
    assert correct_fragments(ocr,printed)==expected

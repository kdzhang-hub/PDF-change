"""Rebuild visible flat-page graphics while keeping pictures and symbols whole."""
import cv2
import numpy as np

from .models import LayerElement,PathCommand


def distance(rgb,background):
    return np.max(np.abs(rgb.astype(np.int16)-background),axis=2)


def components(mask):
    _,labels,stats,_=cv2.connectedComponentsWithStats(mask.astype(np.uint8),8)
    return labels,enumerate(stats[1:],1)


def rectangle(rgb,contrast,x,y,width,height):
    """Prove an opaque photo rectangle, including lighter clothing below the seed."""
    rows=(contrast[y:y+round(height*1.55),x:x+width]>2).mean(axis=1)
    ends=np.flatnonzero(rows<.86)
    if not len(ends):return None
    height_full=int(ends[0])
    if not .9*height<=height_full<=height*1.5:return None
    region=rgb[y:y+height_full,x:x+width]
    patch=contrast[y:y+height_full,x:x+width]>2
    if min(patch[:,0].mean(),patch[:,-1].mean(),patch[-1].mean())<.92:return None
    outer=[contrast[y-1,x:x+width],contrast[y:y+height_full,x-1],contrast[y:y+height_full,x+width]]
    if any(np.mean(edge<=2)<.90 for edge in outer):return None
    palette=np.unique((region[::4,::4]//16).reshape(-1,3),axis=0)
    if len(palette)>=24:
        return height_full,True
    # A small palette can still contain a complete illustration. Verify that
    # the second colour occupies the interior, away from edge antialiasing.
    inset=max(3,round(min(width,height_full)*.06))
    interior=region[inset:-inset,inset:-inset]
    dominant=np.median(region[:,[0,-1]],axis=(0,1))
    if interior.size and .08<=np.mean(distance(interior,dominant)>40)<=.74:
        return height_full,False
    return None


def polygon(region,core,background,wide):
    """Accept only filled, low-complexity silhouettes supported by local pixels."""
    contours,_=cv2.findContours(core.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if len(contours)!=1:return None
    vertices=cv2.approxPolyDP(contours[0],1.65 if wide else .8,True).reshape(-1,2)
    if not 4<=len(vertices)<=12:return None
    fitted=np.zeros(core.shape,np.uint8)
    cv2.fillPoly(fitted,[vertices],1)
    fitted=fitted.astype(bool)
    if (fitted&core).sum()/max(1,(fitted|core).sum())<.94:return None
    interior=cv2.erode(core.astype(np.uint8),np.ones((3,3),np.uint8))>0
    pixels=region[interior] if interior.sum()>=8 else region[core]
    fill=np.median(pixels,axis=0).astype(np.int16)
    if np.mean(np.max(np.abs(pixels.astype(np.int16)-fill),axis=1)<=12)<(.89 if wide else .72):return None
    if not wide:
        if max(fill)>90 or not .2<=np.mean(core)<=.60:return None
        if min(np.mean(core==core[:,::-1]),np.mean(core==core[::-1]))<.80:return None
    # Assign only the matching antialias fringe. Nearby unrelated ink stays put.
    near=cv2.dilate(fitted.astype(np.uint8),np.ones((3,3),np.uint8),iterations=2)>0
    delta=region.astype(np.float32)-background
    paint=(fill-background).astype(np.float32)
    alpha=(delta@paint)/max(1,float(paint@paint))
    match=np.max(np.abs(delta-alpha[:,:,None]*paint),axis=2)<=12
    return vertices,fill,core|(near&match&(alpha>0)&(alpha<=1.08))


def restore(project,layer,image):
    """Return independent well-supported objects or leave the source alone."""
    from .raster import save_image
    height,width=image.shape[:2]
    if (layer.source not in ('image-input','pdf-image') or layer.opacity<.999 or layer.rotation
            or min(height,width)<300 or np.any(image[:,:,3]!=255)):
        return []
    rgb=image[:,:,:3].copy()
    background=np.median(rgb[::8,::8],axis=(0,1)).astype(np.int16)
    if min(background)<220 or np.mean(distance(rgb,background)==0)<.75:return []
    contrast=distance(rgb,background)
    labels,stats=components(contrast>24)
    photos=[];pictures=[]
    for owner,(x,y,w,h,area) in stats:
        if not (.065*width<w<.45*width and .055*height<h<.48*height and .55<w/h<2.0
                and 0<x<x+w<width and y>0 and area/(w*h)>.65):
            continue
        rectangle_fit=rectangle(rgb,contrast,x,y,w,h)
        if rectangle_fit:
            end,is_photo=rectangle_fit
            captured=photos if is_photo else pictures
            captured.append((x,y,x+w,y+end,image[y:y+end,x:x+w].copy()))
            rgb[y:y+end,x:x+w]=background
    contrast=distance(rgb,background)
    labels,stats=components(contrast>24)
    shapes=[];icons=[]
    for owner,(x,y,w,h,area) in stats:
        wide=w>=width*.27 and w>=h*8 and h<=height*.13
        compact=w>=6 and h>=6 and .75<=w/h<=1.28 and max(w,h)<=width*.035
        if wide or compact:
            left=max(0,x-2);top=max(0,y-2);right=min(width,x+w+2);bottom=min(height,y+h+2)
            crop=rgb[top:bottom,left:right]
            core=labels[top:bottom,left:right]==owner
            result=polygon(crop,core,background,wide)
            if result:
                vertices,color,mask=result
                shapes.append((vertices+[left,top],color,'装饰条' if wide else '菱形装饰'))
                crop[mask]=background
                continue
        if not (.02*width<=w<=.12*width and .65<=w/h<=1.7 and .50<=area/(w*h)<=.96):
            continue
        core=labels[y:y+h,x:x+w]==owner
        rows=core.mean(axis=1);columns=core.mean(axis=0)
        if min(rows[:3].max(),rows[-3:].max(),columns[:3].max(),columns[-3:].max())<.84:
            continue
        patch=rgb[y:y+h,x:x+w]
        panel=np.median(patch.reshape(-1,3),axis=0)
        if np.mean((patch.astype(float)-panel).mean(axis=2)>30)<.05:continue
        icons.append((x,y,x+w,y+h,np.dstack([patch.copy(),np.full((h,w),255,np.uint8)])))
        patch[:]=background
    if not shapes or len(photos)+len(pictures)+len(shapes)+len(icons)<2:return []

    sx=layer.width/width;sy=layer.height/height
    def color(value):return '#'+''.join(f'{n:02x}' for n in value)
    def geometry(x0,y0,x1,y1):
        return dict(x=layer.x+x0*sx,y=layer.y+y0*sy,width=(x1-x0)*sx,height=(y1-y0)*sy)
    def path(points):
        return [PathCommand(op='M' if i==0 else 'L',points=[x,y]) for i,(x,y) in enumerate(points)]+[PathCommand(op='Z',points=[])]

    backdrop=LayerElement(id=layer.id,kind='path',name='页面背景',source='local-flat-background',z=layer.z,
        **geometry(0,0,width,height),fill=color(background),restoration_asset=layer.restoration_asset,
        path=path([(0,0),(layer.width,0),(layer.width,layer.height),(0,layer.height)]))
    out=[backdrop]
    remaining=distance(rgb,background)>0
    if remaining.any():
        residual=np.dstack([rgb,remaining.astype(np.uint8)*255])
        out.append(LayerElement(kind='image',name='待校正细节',source='local-flat-detail',z=layer.z+.01,
            **geometry(0,0,width,height),asset=save_image(project,residual,'layout-detail'),
            original_type='image',needs_review=True,restoration_asset=layer.restoration_asset))
    for vertices,fill,name in shapes:
        lo=vertices.min(axis=0).astype(float);hi=vertices.max(axis=0).astype(float)
        # The traced contour is on pixel centres. Expand to the outside edge
        # without translating the object by a whole pixel.
        centre=(lo+hi)/2
        vertices=centre+.5+(vertices-centre)*(hi-lo+1)/np.maximum(1,hi-lo)
        lo=vertices.min(axis=0);hi=vertices.max(axis=0)
        out.append(LayerElement(kind='path',name=name,source='local-flat-shape',z=layer.z+.02,
            **geometry(*lo,*hi),fill=color(fill),path=path((vertices-lo)*[sx,sy]),
            needs_review=True,notes=['根据可见轮廓重建；遮挡部分仍需核对']))
    for captured,name,source in ((photos,'照片','local-flat-photo'),
            (pictures,'矩形图片','local-flat-picture'),(icons,'完整图标','local-flat-icon')):
        for x,y,right,bottom,pixels in captured:
            asset=save_image(project,pixels,source)
            out.append(LayerElement(kind='image',name=name,source=source,z=layer.z+.03,
                **geometry(x,y,right,bottom),asset=asset,restoration_asset=asset,original_type='image',
                content_role='logo' if source=='local-flat-icon' else 'auto',
                needs_review=True,notes=['直接保留矩形范围内的源像素，可整体移动和替换']))
    return out

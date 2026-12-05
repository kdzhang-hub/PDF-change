"""Rebuild visible flat-page graphics while keeping pictures and symbols whole."""
import cv2
import numpy as np

from .models import LayerElement,PathCommand


def distance(rgb,background):
    return np.max(np.abs(rgb.astype(np.int16)-background),axis=2)


def page_background(rgb):
    """Infer an opaque background from visible margins and page-wide support."""
    h,w=rgb.shape[:2]
    sampled=rgb[::8,::8]
    solid=np.median(sampled,axis=(0,1)).astype(np.int16)
    if min(solid)>=220 and np.mean(distance(rgb,solid)==0)>=.75:
        return np.broadcast_to(solid,rgb.shape),None,0
    for angle,oriented in ((90,rgb),(0,rgb.swapaxes(0,1))):
        rows,cols=oriented.shape[:2]
        margin=max(2,cols//60)
        ends=np.stack([np.median(oriented[:,:margin],axis=1),
                       np.median(oriented[:,-margin:],axis=1)],axis=1)
        values=np.mean(ends,axis=1)
        design=np.column_stack((np.ones(rows),(np.arange(rows)+.5)/rows))
        visible=(np.max(np.abs(ends[:,0]-ends[:,1]),axis=1)<=4)&(values.min(axis=1)>=175)
        for _ in range(3):
            if visible.sum()<rows*.72 or np.ptp(design[visible,1])<.83:
                break
            start,change=np.linalg.lstsq(design[visible],values[visible],rcond=None)[0]
            visible&=np.max(np.abs(design@[start,change]-values),axis=1)<=3
        else:
            stops=np.rint([start,start+change]).astype(np.int16)
            if not (visible.sum()>=rows*.72 and np.max(np.abs(stops[0]-stops[1]))>=8
                    and stops.min()>=175 and stops.max()<=255):
                continue
            fill=np.rint(design@np.array([stops[0],stops[1]-stops[0]])).astype(np.int16)
            model=np.broadcast_to(fill[:,None,:],oriented.shape)
            if np.mean(distance(oriented[::4,::4],model[::4,::4])<=3)<.66:
                continue
            return model if angle==90 else model.swapaxes(0,1),(angle,stops),3
    return None,None,0


def texture_plane(rgb):
    """Use visible light paper as support for a separate, replaceable bitmap."""
    h,w=rgb.shape[:2]
    stride=max(2,round(max(h,w)/170))
    samples=rgb[::stride,::stride].astype(np.float32)
    y,x=np.mgrid[:h:stride,:w:stride]
    design=np.stack((np.ones_like(x),x/w,y/h),axis=2).astype(np.float32)
    supported=samples.min(axis=2)>=169
    for _ in range(3):
        if (supported.mean()<.77 or np.count_nonzero(supported[0])<supported.shape[1]*.55
                or np.count_nonzero(supported[-1])<supported.shape[1]*.55
                or min(supported[:,0].mean(),supported[:,-1].mean())<.55):
            return None
        parameters=np.linalg.lstsq(design[supported],samples[supported],rcond=None)[0]
        delta=np.max(np.abs(design@parameters-samples),axis=2)
        supported&=delta<=19
    if supported.mean()<.77 or not 2.5<=np.median(delta[supported])<=10:
        return None
    horizontal=(np.arange(w,dtype=np.float32)/w)[:,None]*parameters[1]
    vertical=(np.arange(h,dtype=np.float32)/h)[:,None]*parameters[2]
    plane=np.empty(rgb.shape,np.int16)
    for top in range(0,h,256):
        bottom=min(h,top+256)
        values=parameters[0]+vertical[top:bottom,None,:]+horizontal[None,:,:]
        plane[top:bottom]=np.rint(np.clip(values,0,255))
    return plane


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
    alpha=np.sum(delta*paint,axis=2)/np.maximum(1,np.sum(paint*paint,axis=2))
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
    background,gradient,tolerance=page_background(rgb)
    textured=background is None
    if textured:
        background=texture_plane(rgb)
        if background is None:return []
        separate=distance(rgb,background)>19
        clean_base=np.where(separate[:,:,None],background,rgb)
    else:
        clean_base=background
    contrast=distance(rgb,background)
    rectangle_contrast=distance(rgb,clean_base) if textured else contrast
    labels,stats=components(contrast>24)
    photos=[];pictures=[]
    for owner,(x,y,w,h,area) in stats:
        if not (.065*width<w<.45*width and .055*height<h<.48*height and .55<w/h<2.0
                and 0<x<x+w<width and y>0 and area/(w*h)>.65):
            continue
        rectangle_fit=rectangle(rgb,rectangle_contrast,x,y,w,h)
        if rectangle_fit:
            end,is_photo=rectangle_fit
            captured=photos if is_photo else pictures
            captured.append((x,y,x+w,y+end,image[y:y+end,x:x+w].copy()))
            if textured:
                clean_base[y:y+end,x:x+w]=background[y:y+end,x:x+w]
            rgb[y:y+end,x:x+w]=clean_base[y:y+end,x:x+w]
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
            painted=background[top:bottom,left:right]
            result=polygon(crop,core,painted,wide)
            if result:
                vertices,color,mask=result
                shapes.append((vertices+[left,top],color,'装饰条' if wide else '菱形装饰'))
                crop[mask]=clean_base[top:bottom,left:right][mask]
                continue
        if not (.02*width<=w<=.12*width and .65<=w/h<=1.7 and area/(w*h)>=.50):
            continue
        core=labels[y:y+h,x:x+w]==owner
        rows=core.mean(axis=1);columns=core.mean(axis=0)
        if min(rows[:3].max(),rows[-3:].max(),columns[:3].max(),columns[-3:].max())<.84:
            continue
        patch=rgb[y:y+h,x:x+w]
        panel=np.median(patch.reshape(-1,3),axis=0)
        border=np.concatenate((patch[0],patch[-1],patch[:,0],patch[:,-1]))
        if np.mean(np.max(np.abs(border.astype(float)-panel),axis=1)<=20)<.84:continue
        if np.mean((patch.astype(float)-panel).mean(axis=2)>30)<.05:continue
        icons.append((x,y,x+w,y+h,np.dstack([patch.copy(),np.full((h,w),255,np.uint8)])))
        if textured:
            # Interior logo colours can coincide with the estimated paper.
            # A proved opaque panel owns the entire rectangle, including them.
            clean_base[y:y+h,x:x+w]=background[y:y+h,x:x+w]
        patch[:]=clean_base[y:y+h,x:x+w]
    if not gradient and (not shapes or len(photos)+len(pictures)+len(shapes)+len(icons)<2):return []

    sx=layer.width/width;sy=layer.height/height
    def color(value):return '#'+''.join(f'{n:02x}' for n in value)
    def geometry(x0,y0,x1,y1):
        return dict(x=layer.x+x0*sx,y=layer.y+y0*sy,width=(x1-x0)*sx,height=(y1-y0)*sy)
    def path(points):
        return [PathCommand(op='M' if i==0 else 'L',points=[x,y]) for i,(x,y) in enumerate(points)]+[PathCommand(op='Z',points=[])]

    style={'fill':color(background[0,0])}
    if gradient:
        angle,stops=gradient
        style.update(fill_gradient=[color(value) for value in stops],fill_gradient_angle=angle,
                     fill_gradient_positions=[0,1],needs_review=True,inferred=True,
                     notes=['根据可见页边重建渐变，遮挡区域为拟合结果'])
    backdrop=LayerElement(id=layer.id,kind='path',name='页面背景',source='local-flat-background',z=layer.z,
        **geometry(0,0,width,height),**style,restoration_asset=layer.restoration_asset,
        path=path([(0,0),(layer.width,0),(layer.width,layer.height),(0,layer.height)]))
    if textured:
        fill=np.dstack((clean_base.astype(np.uint8),np.full((height,width),255,np.uint8)))
        backdrop=LayerElement(id=layer.id,kind='image',name='可替换纹理背景',source='local-texture-background',
            z=layer.z,**geometry(0,0,width,height),asset=save_image(project,fill,'texture-background'),
            restoration_asset=layer.restoration_asset,original_type='image',inferred=True,needs_review=True,
            notes=['保留可见底纹，遮挡区域采用局部色面估计；移开对象后请检查纹理'])
    out=[backdrop]
    remaining=distance(rgb,clean_base)>tolerance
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

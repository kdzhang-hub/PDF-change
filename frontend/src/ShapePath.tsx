import {Path} from 'react-konva';
import type {LayerElement} from './types';
import {gradientLine} from './gradientGeometry';

export function ShapePath({layer:l}:{layer:LayerElement}){
 const colours=l.fill_gradient||[],line=gradientLine(l.width,l.height,l.fill_gradient_angle??90);
 const gradient=colours.length?{fillPriority:'linear-gradient' as const,fillLinearGradientStartPoint:line.start,fillLinearGradientEndPoint:line.end,
  fillLinearGradientColorStops:colours.flatMap((colour,index)=>[l.fill_gradient_positions?.[index]??index/(colours.length-1),colour])}:{};
 return <Path data={l.path.map(c=>c.op+c.points.join(' ')).join(' ')} fill={l.fill||undefined} {...gradient}
  stroke={l.stroke||undefined} strokeWidth={l.stroke_width} fillEnabled={!!l.fill||!!colours.length} strokeEnabled={!!l.stroke}
  opacity={l.fill||colours.length?l.fill_opacity:l.stroke_opacity} fillRule={l.even_odd?'evenodd':'nonzero'} hitStrokeWidth={Math.max(8,l.stroke_width)}/>;
}

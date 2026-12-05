"""Equivalent native colour samples, without changing the scene or object count."""


def shape_gradient_stops(layer):
    colors=layer.fill_gradient
    positions=layer.fill_gradient_positions or [i/(len(colors)-1) for i in range(len(colors))]
    if len(colors)==2 and positions[1]>positions[0]:
        first=[int(colors[0][i:i+2],16) for i in (1,3,5)];last=[int(colors[1][i:i+2],16) for i in (1,3,5)]
        stops=[]
        for step in range(5):
            t=step/4;color='#'+''.join(f'{round(a+(b-a)*t):02x}' for a,b in zip(first,last))
            stops.append((positions[0]+(positions[1]-positions[0])*t,color))
        return stops
    return list(zip(positions,colors))

"""Shared fixed-port Graphviz renderer; no case/model assumptions."""
import hashlib
import json
import subprocess
from pathlib import Path
from PIL import Image

FONT = 'Noto Sans CJK SC'


def q(text):
    return json.dumps(text, ensure_ascii=False)



def validate_layout(nodes,routes,summary):
    """Reject wrong topology, non-midpoint endpoints, or lines through boxes."""
    observed=set()
    for edge in routes:
        a,b=edge['source'],edge['target']
        am,bm=nodes[a]['module'],nodes[b]['module']
        if am and bm: observed.add((am,bm))
        points=edge['points']
        for key,port,point in [(a,edge['tailport'],points[0]),(b,edge['headport'],points[-1])]:
            n=nodes[key]; x,y,w,h=(n[k] for k in ('x','y','w','h'))
            expected={'n':(x,y+h/2),'s':(x,y-h/2),'e':(x+w/2,y),'w':(x-w/2,y)}[port]
            if tuple(point)!=expected: raise ValueError(f'Non-midpoint endpoint: {a}->{b}')
        for p0,p1 in zip(points,points[1:]):
            if p0[0]!=p1[0] and p0[1]!=p1[1]: raise ValueError(f'Diagonal route: {a}->{b}')
            for key,n in nodes.items():
                # Endpoint contact is allowed; intersections with interiors are not.
                l,r=n['x']-n['w']/2+.1,n['x']+n['w']/2-.1
                d,u=n['y']-n['h']/2+.1,n['y']+n['h']/2-.1
                if p0[0]==p1[0]:
                    hit=l<p0[0]<r and max(min(p0[1],p1[1]),d)<min(max(p0[1],p1[1]),u)
                else:
                    hit=d<p0[1]<u and max(min(p0[0],p1[0]),l)<min(max(p0[0],p1[0]),r)
                if hit: raise ValueError(f'{a}->{b} crosses {key}')
    expected={(e['source'],e['target']) for e in summary['edges']}
    if expected!=observed: raise ValueError(f'Topology differs: missing {expected-observed}; extra {observed-expected}')



def spline(points):
    # Graphviz explicit edge positions are cubic Beziers; collinear control points
    # give exact straight segments without introducing rounded/looping routes.
    tip=points[-1]; before=points[-2]
    dx,dy=tip[0]-before[0],tip[1]-before[1]; length=abs(dx)+abs(dy)
    end=(tip[0]-dx/length*7,tip[1]-dy/length*7)
    curve=[tuple(p) for p in points[:-1]]+[end]
    coords=[curve[0]]
    for a,b in zip(curve,curve[1:]):
        coords.extend([(a[0]+(b[0]-a[0])/3,a[1]+(b[1]-a[1])/3),
                       (a[0]+2*(b[0]-a[0])/3,a[1]+2*(b[1]-a[1])/3),b])
    return 'e,'+','.join(map(str,tip))+' '+' '.join(f'{x:.3f},{y:.3f}' for x,y in coords)



def make_dot(nodes,routes,graph_name='Network'):
    colors={'backbone':('#edf3fb','#426b9c'),'neck':('#eff7f1','#477a57'),
            'head':('#fff5e7','#a3732b'),'output':('#f3f4f6','#68717c')}
    lines=['// Fixed-position DOT. Render: neato -n2 -Tsvg <source.dot> -o <figure.svg>',
           f'digraph {graph_name} {{',
           'graph [layout=neato, notranslate=true, overlap=true, splines=true, size="10.8,8.1", '
           f'dpi=72, pad="0.09", margin=0, bgcolor="white", fontname={q(FONT)}];',
           f'node [shape=box, style="rounded,filled", fontname={q(FONT)}, fontsize=16, fixedsize=true, margin=0, penwidth=1.0];',
           f'edge [fontname={q(FONT)}, fontsize=13, color="#526577", penwidth=1.0, arrowsize=0.65, headclip=false, tailclip=false];']
    for key,n in nodes.items():
        attrs=[f'label={q(n["label"])}',f'pos="{n["x"]},{n["y"]}!"',
               f'width={n["w"]/72:.6f}',f'height={n["h"]/72:.6f}']
        if n['role'] in ('title','label'):
            attrs.extend(['shape=plaintext','style=""','fontcolor="#283645"',
                          'fontsize='+('22' if n['role']=='title' else '16')])
        else:
            fill,color=colors[n['role']]; attrs.extend([f'fillcolor="{fill}"',f'color="{color}"'])
        lines.append(f'  {key} [{", ".join(attrs)}];')
    for i,e in enumerate(routes):
        attrs=[f'id="edge{i}"',f'tailport={e["tailport"]}',f'headport={e["headport"]}',f'pos="{spline(e["points"])}"']
        if e['kind']=='skip': attrs+=['color="#748a7b"']
        lines.append(f'  {e["source"]} -> {e["target"]} [{", ".join(attrs)}];')
    lines.append('}')
    return '\n'.join(lines)+'\n'



def render_layout(nodes,routes,summary,out,stem,graph_name,layout_description=''):
    """Share the reviewed styling and geometry checks without copying the model."""
    validate_layout(nodes,routes,summary)
    out=Path(out); source=out/(stem+'.dot')
    source.write_text(make_dot(nodes,routes,graph_name),encoding='utf-8',newline='\n')
    for ext in ('svg','png','pdf'):
        args=['neato','-n2',f'-T{ext}']
        if ext=='png': args+=['-Gdpi=120']
        result=subprocess.run([*args,str(source),'-o',str(out/(stem+'.'+ext))],capture_output=True)
        if result.returncode or result.stderr:
            raise RuntimeError(result.stderr.decode(errors='replace'))
    # Check Graphviz's actual emitted endpoints, not only the input port flags.
    result=subprocess.run(['neato','-n2','-Tjson',str(source)],capture_output=True,check=True)
    emitted=json.loads(result.stdout)
    edge_by_id={e['id']:e for e in emitted['edges']}
    for i,route in enumerate(routes):
        edge=edge_by_id[f'edge{i}']
        start=next(op['points'][0] for op in edge['_draw_'] if op['op']=='b')
        tip=next(op['points'][1] for op in edge['_hdraw_'] if op['op']=='P')
        if max(abs(a-b) for a,b in zip(start,route['points'][0]))>.02:
            raise ValueError(f'Graphviz moved tail of edge{i}')
        perp=0 if route['headport'] in ('n','s') else 1
        if abs(tip[perp]-route['points'][-1][perp])>.02:
            raise ValueError(f'Graphviz moved head off midpoint on edge{i}')
    with Image.open(out/(stem+'.png')) as image: size=list(image.size)
    if size[0]>1600 or size[1]>1000: raise ValueError(f'Preview exceeds target: {size}')
    return dict(stem=stem,renderer='Graphviz DOT / neato -n2',pixels=size,
                layout=layout_description,
                validation=dict(midpoint_edges=len(routes),box_interior_collisions=0,topology_matches_summary=True),
                files={ext:dict(path=stem+'.'+ext,sha256=hashlib.sha256((out/(stem+'.'+ext)).read_bytes()).hexdigest())
                       for ext in ('dot','pdf','svg','png')})

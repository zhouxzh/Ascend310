"""Registry-hash-locked CCNet ONNX architecture, in the approved DOT style.

Only static ONNX analysis is performed. No inference, asset changes or board work.
"""
import argparse
import collections
import json
from pathlib import Path

import onnx

from graphviz_renderer import render_layout, validate_layout
from onnx_graph import dump, extract

STEM='ccnet-palm-encoder-architecture'
MODEL_SHA='bfc5c6349239083a376a7f03d9f068ab2fddd3c6a09dad1fe5140779a1127012'


def collapse_ccnet(graph):
    if graph['onnx_sha256']!=MODEL_SHA or len(graph['nodes'])!=527:
        raise ValueError('CCNet graph differs from the reviewed model')
    if graph['inputs'][0]['shape']!=['n',1,128,128] or graph['outputs'][0]['shape']!=['n',2048]:
        raise ValueError('Unreviewed CCNet input/output contract')
    groups={'parameters':list(range(9))}
    for branch,start in enumerate((9,172,335),1):
        for suffix,lo,hi in [('g1',0,33),('c1',34,72),('g2',73,106),('c2',107,145),('flat',146,162)]:
            ids=list(range(start+lo,start+hi+1))
            groups[f'cb{branch}_{suffix}']=ids
            if any(not graph['nodes'][i]['name'].startswith(f'/cb{branch}/')
                   and graph['nodes'][i]['op']!='Constant' for i in ids):
                raise ValueError('CCNet branch scope or boundary changed')
    groups.update(fusion=list(range(498,523)),fc=[523],fc1=[524],norm=[525,526])
    assignment={i:key for key,ids in groups.items() for i in ids}
    if sorted(i for ids in groups.values() for i in ids)!=list(range(527)):
        raise ValueError('CCNet node partition is not complete and unique')
    # The first nine Identity operators alias initializer parameters. They are not
    # palm-image feature flow; keep their dependencies in a separate evidence set.
    if any(graph['nodes'][i]['op']!='Identity' for i in groups['parameters']):
        raise ValueError('Parameter-only helper partition changed')
    edges=collections.defaultdict(list); parameter_edges=[]
    for edge in graph['edges']:
        a,b=assignment[edge['source']],assignment[edge['target']]
        if a==b: continue
        if a=='parameters' or b=='parameters': parameter_edges.append(edge)
        else: edges[a,b].append(edge)
    return dict(onnx_sha256=graph['onnx_sha256'],modules=[
        dict(id=key,node_ids=ids,role='parameter_helpers_not_drawn' if key=='parameters' else 'feature_flow')
        for key,ids in groups.items()],
        edges=[dict(source=a,target=b,evidence=v) for (a,b),v in edges.items()],
        parameter_edges=parameter_edges,
        granularity='three parallel two-level Gabor branches; parameter Identity aliases not drawn')


def model_layout(graph):
    def shape(index):
        _,c,h,w=graph['nodes'][index]['output_shapes'][0]
        if not all(isinstance(v,int) for v in (c,h,w)):
            raise ValueError('Spatial/channel dimensions not inferred')
        return f'{h}×{w}×{c}'

    nodes={}; routes=[]

    def node(key,x,y,w,h,label,role,module=None):
        nodes[key]=dict(x=x,y=y,w=w,h=h,label=label,role=role,module=module)

    node('title',390,560,760,36,'CCNet 掌纹特征编码器','title')
    node('input',390,500,250,52,'灰度掌纹ROI\n[1, 1, 128, 128]','backbone')
    for i,(x,start,kernel) in enumerate([(130,9,35),(390,172,17),(650,335,7)],1):
        key=f'cb{i}'
        node(key+'_g1',x,420,210,52,f'CB{i} · Gabor① {kernel}×{kernel}\n{shape(start+33)}','backbone',key+'_g1')
        node(key+'_c1',x,340,210,78,'三轴Softmax + SE\n5×5卷积 + 2×2池化\n'+shape(start+72),'neck',key+'_c1')
        node(key+'_g2',x,250,210,52,f'CB{i} · Gabor② {kernel}×{kernel}\n{shape(start+106)}','backbone',key+'_g2')
        node(key+'_c2',x,170,210,78,'三轴Softmax + SE\n5×5卷积 + 2×2池化\n'+shape(start+145),'neck',key+'_c2')
        node(key+'_flat',x,90,210,52,'展开与级内拼接\n3600 + 784 = 4384','head',key+'_flat')
    node('fusion',390,10,450,52,'三分支特征拼接\n4384×3 = 13152维','head','fusion')
    node('fc',130,-70,210,52,'全连接层\n13152 → 4096','output','fc')
    node('fc1',390,-70,210,52,'全连接层\n4096 → 2048','output','fc1')
    node('norm',650,-70,210,52,'L2归一化\n[1, 2048] embedding','output','norm')

    def anchor(key,port):
        n=nodes[key]; x,y,w,h=(n[k] for k in ('x','y','w','h'))
        return {'n':(x,y+h/2),'s':(x,y-h/2),'e':(x+w/2,y),'w':(x-w/2,y)}[port]

    def edge(a,b,ap='s',bp='n',via=(),kind='main'):
        points=[anchor(a,ap),*via,anchor(b,bp)]
        points=[p for j,p in enumerate(points) if j==0 or p!=points[j-1]]
        routes.append(dict(source=a,target=b,tailport=ap,headport=bp,points=points,kind=kind))

    for i,x in enumerate((130,390,650),1):
        key=f'cb{i}'
        edge('input',key+'_g1',via=[(390,460),(x,460)])
        edge(key+'_g1',key+'_c1')
        # The second Gabor reads the RAW first Gabor response, not the pooled
        # first feature. This bypass is essential to the exported CCNet topology.
        edge(key+'_g1',key+'_g2','e','e',[(x+126,420),(x+126,250)],'skip')
        edge(key+'_g2',key+'_c2')
        edge(key+'_c1',key+'_flat','w','w',[(x-126,340),(x-126,90)],'skip')
        edge(key+'_c2',key+'_flat')
        edge(key+'_flat','fusion',via=[(x,50),(390,50)])
    edge('fusion','fc',via=[(390,-30),(130,-30)])
    edge('fc','fc1','e','w')
    edge('fc1','norm','e','w')
    return nodes,routes


def build(root):
    root=Path(root).resolve(); out=root/'src/experiment/img4'
    registry=json.loads((root/'samples/case4/models/registry.json').read_text(encoding='utf-8'))
    entry=next(m for m in registry['models'] if m['id']=='ccnet')
    asset=entry['assets']['reference_onnx']
    if asset['sha256']!=MODEL_SHA: raise ValueError('Registry CCNet SHA changed: review is required')
    path=root/'samples/case4'/asset['path']
    if path.stat().st_size!=asset['bytes']: raise ValueError('CCNet asset bytes differ from registry')
    graph=extract(path)
    summary=collapse_ccnet(graph)
    model=onnx.load(path,load_external_data=False)
    kernels={i:list(next(a.ints for a in model.graph.node[i].attribute if a.name=='kernel_shape'))
             for i in (42,115,205,278,368,441)}
    if kernels!={42:[35,35],115:[35,35],205:[17,17],278:[17,17],368:[7,7],441:[7,7]}:
        raise ValueError('Gabor kernels differ from the displayed labels')
    weight_dims={t.name:list(t.dims) for t in model.graph.initializer}
    if weight_dims['net.fc.weight']!=[4096,13152] or weight_dims['net.fc1.weight']!=[2048,4096]:
        raise ValueError('CCNet fully-connected dimensions changed')
    del model
    nodes,routes=model_layout(graph)
    validate_layout(nodes,routes,summary)
    result=render_layout(nodes,routes,summary,out,STEM,'CCNet',
                         'three parallel two-level Gabor branches; horizontal embedding projection')
    dump(out/'ccnet-onnx-nodes.json',graph)
    dump(out/'ccnet-architecture-summary.json',summary)
    manifest=dict(kind='CCNet ONNX-derived Graphviz DOT figure',onnx=path.relative_to(root).as_posix(),
                  onnx_sha256=graph['onnx_sha256'],source_verified_this_run=True,
                  source_revision=entry['revision'],source=entry['source'],node_count=len(graph['nodes']),
                  parameter_helper_nodes=9,batch_display=1,original_batch='dynamic n',human_review='pending',**result)
    dump(out/'ccnet-architecture-manifest.json',manifest)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',type=Path,default=Path.cwd())
    print(json.dumps(build(parser.parse_args().root),ensure_ascii=False,indent=2))

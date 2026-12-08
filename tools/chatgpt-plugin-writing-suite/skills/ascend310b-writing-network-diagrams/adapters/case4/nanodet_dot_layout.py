"""NanoDet-specific topology and coordinates in the shared DOT style."""
from graphviz_renderer import make_dot, validate_layout, render_layout

STEM = 'nanodet-plus-m-320-architecture'


def model_layout(graph):
    # H x W x C comes from the saved ONNX inference, not the model family name.
    def shape(index):
        _, c, h, w = graph['nodes'][index]['output_shapes'][0]
        return f'{h}×{w}×{c}'

    nodes = {}

    def node(key, x, y, w, h, label, role, module=None):
        nodes[key] = dict(x=x, y=y, w=w, h=h, label=label, role=role, module=module)

    node('input', 100, 460, 132, 52, '输入图像\n320×320×3', 'backbone')
    for key, y, index, title in [('stem',400,2,'Stem'), ('stage2',340,47,'阶段2'),
                                  ('stage3',280,136,'阶段3'), ('stage4',220,181,'阶段4')]:
        node(key,100,y,132,52,f'{title}\n{shape(index)}','backbone',key)
    node('lateral',370,460,152,52,'横向投影 / Lateral\n3路特征 → 96通道','neck','reduce0')
    for key,y,index,title,module in [
        ('td1',400,200,'自顶向下1 / TD1','topdown0'),
        ('td2',340,213,'自顶向下2 / TD2','topdown1'),
        ('bu1',280,229,'自底向上1 / BU1','bottomup0'),
        ('bu2',220,245,'自底向上2 / BU2','bottomup1'),
        ('extra',160,254,'扩展层 / Extra','extra')]:
        node(key,370,y,152,52,f'{title}\n{shape(index)}','neck',module)
    for i,(x,count,stride) in enumerate([(100,1600,8),(270,400,16),(440,100,32),(610,25,64)]):
        dims=graph['nodes'][267+13*i]['output_shapes'][0]
        tensor='['+', '.join(map(str,dims))+']'
        node(f'h{i}',x,65,146,54,f'P{i+3} 检测头 · s={stride}\n{tensor}','head',f'head_s{stride}')
    node('pack',355,-10,450,56,'拼接 + 转置 → [1, 2125, 34]\n2类分数 + 32个DFL logits','output','pack')
    node('title',355,542,660,36,'NanoDet-Plus-m 320','title')
    node('label_b',100,503,150,28,'主干网络','label')
    node('label_n',370,503,220,28,'多尺度融合颈部','label')
    node('label_h',100,145,180,28,'并行检测头','label')

    def anchor(key, port):
        n=nodes[key]; x,y,w,h=(n[k] for k in ('x','y','w','h'))
        return {'n':(x,y+h/2),'s':(x,y-h/2),'e':(x+w/2,y),'w':(x-w/2,y)}[port]

    routes=[]

    def edge(a,b,ap='s',bp='n',via=(),kind='main'):
        points=[anchor(a,ap),*via,anchor(b,bp)]
        # Remove adjacent duplicates, retaining the actual orthogonal bends.
        points=[p for i,p in enumerate(points) if i==0 or p!=points[i-1]]
        routes.append(dict(source=a,target=b,tailport=ap,headport=bp,points=points,kind=kind))

    for a,b in zip(['input','stem','stage2','stage3'],['stem','stage2','stage3','stage4']):
        edge(a,b)
    # All three tensors enter the grouped lateral module at its west midpoint.
    for a,lane,y in [('stage2',190,340),('stage3',210,280),('stage4',230,220)]:
        edge(a,'lateral','e','w',[(lane,y),(lane,460)],'tap')
    for a,b in zip(['lateral','td1','td2','bu1','bu2'],['td1','td2','bu1','bu2','extra']):
        edge(a,b)
    edge('lateral','td2','e','e',[(478,460),(478,340)],'skip')
    edge('lateral','bu2','e','e',[(498,460),(498,220)],'skip')
    edge('lateral','extra','e','e',[(518,460),(518,160)],'skip')
    edge('td1','bu1','w','w',[(282,400),(282,280)],'skip')
    edge('td2','h0','w','n',[(248,340),(248,110),(100,110)],'prediction')
    # Shared 8-point stem is an intentional branch before the next fusion block.
    edge('bu1','h1','s','n',[(370,250),(270,250)],'prediction')
    edge('bu2','h2','w','n',[(282,220),(282,100),(440,100)],'prediction')
    edge('extra','h3','s','n',[(370,128),(610,128)],'prediction')
    for i,x in enumerate([100,270,440,610]):
        edge(f'h{i}','pack','s','n',[(x,26),(355,26)],'output')
    return nodes,routes



def render(graph,summary,out):
    nodes,routes=model_layout(graph)
    return render_layout(nodes,routes,summary,out,STEM,'NanoDet','vertical backbone and neck; horizontal P3-P6 heads')

"""PicoDet graph-specific layout using the approved NanoDet visual style."""
from graphviz_renderer import render_layout

STEM='picodet-xs-320-architecture'


def model_layout(graph):
    def shape(index):
        _,c,h,w=graph['nodes'][index]['output_shapes'][0]
        return f'{h}×{w}×{c}'

    nodes={}

    def node(key,x,y,w,h,label,role,module=None):
        nodes[key]=dict(x=x,y=y,w=w,h=h,label=label,role=role,module=module)

    node('input',100,520,132,52,'输入图像\n320×320×3','backbone')
    stages=[('stem',460,3,'Stem','stem'),
            ('s2',400,11,'步长2','backbone_s2'),
            ('s4',340,27,'步长4','backbone_s4'),
            ('s8',280,43,'步长8','backbone_s8'),
            ('s16',220,91,'步长16','backbone_s16'),
            ('s32',160,129,'步长32','backbone_s32')]
    for key,y,index,title,module in stages:
        node(key,100,y,132,52,f'{title}\n{shape(index)}','backbone',module)
    node('lateral',370,460,152,52,'横向投影 / Lateral\n3路特征 → 96通道','neck','lateral')
    neck=[('td1',400,164,'自顶向下1 / TD1','topdown_s16'),
          ('td2',340,187,'自顶向下2 / TD2','topdown_s8'),
          ('bu1',280,217,'自底向上1 / BU1','bottomup_s16'),
          ('bu2',220,247,'自底向上2 / BU2','bottomup_s32'),
          ('extra',160,265,'扩展层 / Extra','extra')]
    for key,y,index,title,module in neck:
        node(key,370,y,152,52,f'{title}\n{shape(index)}','neck',module)
    for i,(x,stride) in enumerate([(100,8),(270,16),(440,32),(610,64)]):
        cls=graph['outputs'][i]['shape']; reg=graph['outputs'][i+4]['shape']
        tensor=lambda dims:'['+','.join(map(str,dims))+']'
        node(f'h{i}',x,65,160,78,
             f'P{i+3} 检测头 · s={stride}\n分类 {tensor(cls)}\nDFL {tensor(reg)}',
             'head',f'head_s{stride}')
    # This is a contract note, NOT a concatenation/merge operator. The eight
    # outputs remain inside their respective head boxes and have no common edge.
    node('outputs',355,-35,600,56,'八路独立输出：分类×4 + DFL回归×4\nDFL解码与类别内NMS位于图外','output')
    node('title',355,602,660,36,'PicoDet-XS 320','title')
    node('label_b',100,563,150,28,'主干网络','label')
    node('label_n',370,503,220,28,'多尺度融合颈部','label')

    def anchor(key,port):
        n=nodes[key]; x,y,w,h=(n[k] for k in ('x','y','w','h'))
        return {'n':(x,y+h/2),'s':(x,y-h/2),'e':(x+w/2,y),'w':(x-w/2,y)}[port]

    routes=[]

    def edge(a,b,ap='s',bp='n',via=(),kind='main'):
        points=[anchor(a,ap),*via,anchor(b,bp)]
        points=[p for i,p in enumerate(points) if i==0 or p!=points[i-1]]
        routes.append(dict(source=a,target=b,tailport=ap,headport=bp,points=points,kind=kind))

    backbone=['input','stem','s2','s4','s8','s16','s32']
    for a,b in zip(backbone,backbone[1:]): edge(a,b)
    for a,lane,y in [('s8',190,280),('s16',210,220),('s32',230,160)]:
        edge(a,'lateral','e','w',[(lane,y),(lane,460)],'tap')
    for a,b in zip(['lateral','td1','td2','bu1','bu2'],['td1','td2','bu1','bu2','extra']): edge(a,b)
    edge('lateral','td2','e','e',[(478,460),(478,340)],'skip')
    edge('lateral','bu2','e','e',[(498,460),(498,220)],'skip')
    edge('lateral','extra','e','e',[(518,460),(518,160)],'skip')
    edge('td1','bu1','w','w',[(282,400),(282,280)],'skip')
    edge('td2','h0','w','n',[(248,340),(248,125),(100,125)],'prediction')
    edge('bu1','h1','s','n',[(370,250),(270,250)],'prediction')
    edge('bu2','h2','w','n',[(282,220),(282,115),(440,115)],'prediction')
    edge('extra','h3','s','n',[(370,128),(610,128)],'prediction')
    return nodes,routes


def render(graph,summary,out):
    nodes,routes=model_layout(graph)
    return render_layout(nodes,routes,summary,out,STEM,'PicoDet','vertical backbone and neck; horizontal P3-P6 heads')

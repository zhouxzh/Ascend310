"""Case4 detector partitions and output contracts; shared extraction/rendering."""
import argparse
import collections
import json
from pathlib import Path
from onnx_graph import dims, dump, extract, sha


def collapse(graph, family):
    groups = collections.OrderedDict()
    assignment = {}
    labels = {}
    if family == 'picodet':
        if len(graph['nodes']) != 474 or len(graph['outputs']) != 8:
            raise ValueError('Unreviewed PicoDet graph: require a new partition review')
        # Reviewed inclusive ranges for this exact ONNX SHA. These are neutral
        # graph regions, not inferred framework class names.
        ranges = [
            ('stem',0,3,'Stem'),('backbone_s2',4,11,'主干stride 2'),
            ('backbone_s4',12,27,'主干stride 4'),('backbone_s8',28,43,'主干stride 8'),
            ('backbone_s16',44,91,'主干stride 16'),('backbone_s32',92,129,'主干stride 32'),
            ('lateral',130,141,'三路侧向投影'),('topdown_s16',142,164,'Top-down 1'),
            ('topdown_s8',165,187,'Top-down 2'),('bottomup_s16',188,217,'Bottom-up 1'),
            ('bottomup_s32',218,247,'Bottom-up 2'),('extra',248,265,'额外尺度'),
            ('head_s8',266,317,'预测头 stride 8'),('head_s16',318,369,'预测头 stride 16'),
            ('head_s32',370,421,'预测头 stride 32'),('head_s64',422,473,'预测头 stride 64')]
        for key,start,end,label in ranges:
            labels[key]=label
            for i in range(start,end+1): assignment[i]=key; groups.setdefault(key,[]).append(i)
    else:
        if len(graph['nodes']) != 309 or len(graph['outputs']) != 1 or graph['outputs'][0]['shape'] != [1,2125,34]:
            raise ValueError('Unreviewed NanoDet graph/contract')
        # Use preserved ONNX scopes and verified boundaries from the graph audit.
        ranges=[('stem',0,2,'Stem'),('stage2',3,47,'Backbone stage2'),('stage3',48,136,'Backbone stage3'),('stage4',137,181,'Backbone stage4'),
                ('reduce0',182,187,'FPN reduce 0'),('topdown0',188,200,'Top-down 1'),('topdown1',201,213,'Top-down 2'),
                ('bottomup0',214,229,'Bottom-up 1'),('bottomup1',230,245,'Bottom-up 2'),('extra',246,254,'Extra level'),
                ('head_s8',255,267,'Head stride 8'),('head_s16',268,280,'Head stride 16'),('head_s32',281,293,'Head stride 32'),('head_s64',294,306,'Head stride 64'),('pack',307,308,'预测拼接/转置')]
        for key,start,end,label in ranges:
            labels[key]=label
            for i in range(start,end+1): assignment[i]=key; groups.setdefault(key,[]).append(i)
        for n in graph['nodes']:
            i=n['id']; expected='/backbone/' if i<=181 else '/fpn/' if i<=254 else '/head/'
            if i<307 and not n['name'].startswith(expected): raise ValueError(f'NanoDet reviewed boundary drift at {i}: {n["name"]}')
    if set(assignment) != set(range(len(graph['nodes']))): raise ValueError('partition leaves nodes unassigned')
    modules=[]
    for key,ids in groups.items():
        modules.append(dict(id=key,label=labels[key],node_ids=ids,operators=dict(collections.Counter(graph['nodes'][i]['op'] for i in ids))))
    quotient=collections.defaultdict(list)
    for e in graph['edges']:
        a,b=assignment[e['source']],assignment[e['target']]
        if a!=b: quotient[a,b].append(e)
    edges=[dict(source=a,target=b,evidence=v) for (a,b),v in quotient.items()]
    assert sorted(i for g in modules for i in g['node_ids'])==list(range(len(graph['nodes'])))
    return dict(onnx_sha256=graph['onnx_sha256'],family=family,modules=modules,edges=edges,
                granularity='reviewed ONNX quotient graph; every node and cross-module tensor edge is retained',
                naming_evidence='NanoDet preserved scopes + node index boundaries' if family=='nanodet' else 'reviewed index partitions for exact flattened ONNX SHA; no framework class names inferred')



def render(graph,summary,family,out,plot=None):
    if family == 'nanodet':
        from nanodet_dot_layout import render as draw
    elif family == 'picodet':
        from picodet_dot_layout import render as draw
    else:
        raise ValueError('Unknown detector family')
    return draw(graph,summary,out)



def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.cwd());p.add_argument('--family',choices=('nanodet','picodet'),default='nanodet'); args=p.parse_args()
    root=args.root.resolve(); out=root/'src/experiment/img4'; out.mkdir(parents=True,exist_ok=True)
    specs={'nanodet':('samples/case4/models/onnx/nanodet-all-20261116/sweep/plus-m-320/plus-m-320.onnx','914d21e91426389c56af028bb4858a7f33b534956da5960a843a2ab61eb625c1'),
           'picodet':('samples/case4/models/onnx/picodet-v001/picodet-xs-320-seed-42/picodet-320x320.onnx','bb4b72ba38856db6f79a1e9a239057f55ef903c2128763c341fe9bd7df5026da')}
    manifest_path=out/'detector-architecture-manifest.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {'kind':'ONNX-evidence-bound Graphviz DOT figures','human_review':'pending','models':{}}
    manifest['kind']='ONNX-evidence-bound Graphviz DOT figures'
    for family in (args.family,):
        relative,expected=specs[family]
        path=root/relative
        source_verified=path.is_file()
        if source_verified:
            graph=extract(path)
        else:
            cached=root/'src/experiment/img4'/(family+'-onnx-nodes.json')
            graph=json.loads(cached.read_text(encoding='utf-8'))
        # Expected NanoDet digest is loaded from the canonical contract when present.
        if family=='nanodet':
            contract_path=root/'samples/case4/models/onnx/nanodet-all-20261116/contracts.json'
            if contract_path.exists():
                contracts=json.loads(contract_path.read_text(encoding='utf-8'))
                expected=next((x['onnx_sha256'] for x in contracts['models'] if x['name']=='plus-m-320'), expected)
        if graph['onnx_sha256']!=expected: raise ValueError('Unreviewed model hash '+str(path))
        summary=collapse(graph,family)
        dump(out/(family+'-onnx-nodes.json'),graph);dump(out/(family+'-architecture-summary.json'),summary)
        # Full node graph for independent inspection; Netron opens the original ONNX.
        raw=['digraph G { graph [rankdir=LR]; node [shape=box];']
        raw += [f'n{n["id"]} [label='+json.dumps(str(n['id'])+' '+n['name']+' '+n['op'])+'];' for n in graph['nodes']]
        raw += [f'n{e["source"]} -> n{e["target"]};' for e in graph['edges']];raw+=['}']
        rawpath=root/'tmp/case4-detector-diagrams'/(family+'-onnx-nodes.dot');rawpath.parent.mkdir(parents=True,exist_ok=True);rawpath.write_text('\n'.join(raw),encoding='utf-8')
        manifest['models'][family]=dict(onnx=relative,sha256=expected,source_verified_this_run=source_verified,node_count=len(graph['nodes']),edge_count=len(graph['edges']),module_count=len(summary['modules']),**render(graph,summary,family,out,None))
    dump(out/'detector-architecture-manifest.json',manifest)
    print(json.dumps(manifest,ensure_ascii=False,indent=2))



if __name__=='__main__': main()

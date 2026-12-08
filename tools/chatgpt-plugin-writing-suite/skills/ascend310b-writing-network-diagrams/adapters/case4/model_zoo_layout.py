"""Draw one real-edge ONNX quotient diagram per distinct Case4 topology.

This is an architecture overview, not a source-code layer reconstruction. Every
arrow comes from an ONNX tensor edge crossing the displayed partition.
"""
import collections
import glob
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from onnx_graph import extract

OUT_CATALOG='case4-onnx-model-catalog'


def fingerprint(graph):
    # Include the ordered op signature and exact edge endpoints. Histogram-only
    # hashes can incorrectly merge different DAGs with the same op counts.
    payload=dict(inputs=[x['shape'] for x in graph['inputs']],
                 outputs=[x['shape'] for x in graph['outputs']],
                 nodes=[(n['op'],len(n['inputs']),len(n['outputs'])) for n in graph['nodes']],
                 edges=[(e['source'],e['target'],e['target_port']) for e in graph['edges']])
    return hashlib.sha256(json.dumps(payload,separators=(',',':')).encode()).hexdigest()[:12]


def escape(value):
    return json.dumps(str(value),ensure_ascii=False)


def contract(graph):
    def f(shape): return '['+', '.join(map(str,shape))+']'
    if len(graph['outputs'])<=4:return ' + '.join(f(o['shape']) for o in graph['outputs'])
    return f'{len(graph["outputs"])}路输出：'+' / '.join(f(o['shape']) for o in graph['outputs'][:2])+' / …'


def task_label(path):
    parts=set(path.parts)
    if 'kenan_veins' in parts:return '掌静脉分类候选'
    if 'lin_dxin' in parts:return '双输入特征比较候选'
    if 'ppnet' in parts:return 'PPNet嵌入候选'
    if 'palm_ccnet.onnx' in path.name:return '已准入掌纹嵌入器'
    if 'compnet' in path.name.lower():return 'CompNet离线基线'
    if 'picodet' in path.name.lower():return 'PicoDet检测器候选'
    if 'nanodet-plus-m-320-palm' in path.name.lower():return 'NanoDet单类检测器候选'
    if 'nanodet' in path.name.lower():return 'NanoDet检测器'
    return 'ONNX模型候选'


def make_groups(graph,max_groups=8):
    nodes=graph['nodes'];count=len(nodes)
    if count<=max_groups:
        ranges=[(i,i) for i in range(count)]
    else:
        step=(count+max_groups-1)//max_groups
        ranges=[(a,min(a+step,count)-1) for a in range(0,count,step)]
    groups=[];node_to_group={}
    for gi,(a,b) in enumerate(ranges):
        ops=collections.Counter(n['op'] for n in nodes[a:b+1])
        names=[n['name'] for n in nodes[a:b+1] if n['name']]
        prefixes=collections.Counter('/'.join(name.strip('/').split('/')[:2]) for name in names)
        common=prefixes.most_common(1)[0][0] if prefixes else ''
        # Only use a scope label when it dominates the actual grouped nodes;
        # otherwise use neutral node-order wording instead of guessing a layer.
        scope_label=common.replace('_','\\_') if common and prefixes[common]>=max(3,(b-a+1)*0.65) else f'计算阶段 {gi+1}'
        label=f'{scope_label}\nONNX节点 {a}–{b}\n'+', '.join(op for op,_ in ops.most_common(3))
        groups.append(dict(id=f'g{gi}',start=a,end=b,label=label))
        for node_id in range(a,b+1):node_to_group[node_id]=gi
    return groups,node_to_group


def graph_dot(graph,paths,fp):
    groups,node_to_group=make_groups(graph)
    input_names={x['name'] for x in graph['inputs']}
    input_groups=collections.defaultdict(set);output_groups=collections.defaultdict(list);quotient=collections.Counter()
    producer={t:n['id'] for n in graph['nodes'] for t in n['outputs']}
    for n in graph['nodes']:
        gi=node_to_group[n['id']]
        for tensor in n['inputs']:
            if tensor in input_names:input_groups[tensor].add(gi)
    for output in graph['outputs']:
        if output['name'] in producer:output_groups[node_to_group[producer[output['name']]]].append(output)
    for e in graph['edges']:
        a=node_to_group[e['source']];b=node_to_group[e['target']]
        if a!=b:quotient[a,b]+=1
    names=[p.relative_to(ROOT).as_posix() for p in paths]
    model_hashes={hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    is_candidate=any('/candidates/' in n or '/single-palm-v001/' in n for n in names)
    disclaimer=('静态ONNX结构摘要；候选模型不代表生产准入' if is_candidate else '静态ONNX结构摘要；方框按节点段概括')
    lines=[f'digraph topology_{fp} {{',
      ' graph [rankdir=TB, fontname="Noto Sans CJK SC", fontsize=18, size="8.5,8.5", ratio="compress", dpi=90, pad="0.12", nodesep="0.30", ranksep="0.46", splines="ortho", bgcolor="white", label="'+task_label(paths[0])+f' · 拓扑 {fp[:6]}'+'", labelloc=t, labeljust=l];',
      ' node [fontname="Noto Sans CJK SC", fontsize=18, margin="0.14,0.10", height=0.76, shape=box, style="rounded,filled", color="#607D8B", fillcolor="#F5F7FA"];',
      ' edge [fontname="Noto Sans CJK SC", fontsize=12, color="#546E7A", arrowsize=0.68, penwidth=1.0];']
    for gi,g in enumerate(groups):
        lines.append(f' g{gi} [label={escape(g["label"])}];')
    input_contract={item['name']:item['shape'] for item in graph['inputs']}
    for index,(tensor,gis) in enumerate(sorted(input_groups.items())):
        lines.append(f' input_{index} [label='+escape(f'输入{index+1}\n'+str(input_contract[tensor]))+', fillcolor="#EAF2FF", color="#3157C8"];')
        for gi in sorted(gis): lines.append(f' input_{index} -> g{gi};')
    incoming={i:[] for i in range(len(groups))}; outgoing={i:[] for i in range(len(groups))}
    for a,b in quotient: outgoing[a].append(b); incoming[b].append(a)
    ranks={}
    for i in range(len(groups)):
        ranks[i]=max((ranks[p]+1 for p in incoming[i]),default=0)
    for rank in sorted(set(ranks.values())):
        members='; '.join(f'g{i}' for i in ranks if ranks[i]==rank)
        lines.append(f' {{ rank=same; {members}; }}')
    for (a,b),multiplicity in sorted(quotient.items()):
        lines.append(f' g{a} -> g{b};')
    for gi,outputs in sorted(output_groups.items()):
        shape_text='\n'.join('['+', '.join(map(str,o['shape']))+']' for o in outputs)
        lines.append(f' g{gi} -> output_{gi};')
        lines.append(f' output_{gi} [label='+escape('输出合同\n'+shape_text) + ', fillcolor="#EEF7F0", color="#2E7D4F"];')
    # Keep the figure focused on the computation graph; model paths and SHA
    # lists live in case4-onnx-model-catalog.json rather than a tiny note box.
    lines[1]=lines[1].replace('label="', 'label="'+disclaimer+' · '+str(len(model_hashes))+'个不同SHA · '+str(len(paths))+'个文件 · ')
    lines.append('}')
    return '\n'.join(lines)+'\n',groups,quotient,input_groups,output_groups


ROOT=Path.cwd()


def build(root):
    global ROOT
    ROOT=Path(root).resolve();out=ROOT/'src/experiment/img4';out.mkdir(parents=True,exist_ok=True)
    paths=[Path(p) for p in sorted(glob.glob(str(ROOT/'samples/case4/models'/'**'/'*.onnx'),recursive=True))]
    groups=collections.OrderedDict()
    for path in paths:
        graph=extract(path);fp=fingerprint(graph)
        groups.setdefault(fp,dict(graph=graph,paths=[]))['paths'].append(path)
    manifest=[]
    for fp,record in groups.items():
        graph=record['graph'];model_paths=record['paths'];stem=f'case4-onnx-{fp}'
        dot,nodes,edges,inputs,outputs=graph_dot(graph,model_paths,fp)
        (out/(stem+'.dot')).write_text(dot,encoding='utf-8')
        for ext in ('svg','png','pdf'):
            args=['dot',f'-T{ext}']
            if ext=='png':args+=['-Gdpi=90']
            result=subprocess.run([*args,str(out/(stem+'.dot')),'-o',str(out/(stem+'.'+ext))],capture_output=True)
            if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
        hashes={m['sha256'] for m in (dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in model_paths)}
        manifest.append(dict(fingerprint=fp,stem=stem,node_count=len(graph['nodes']),group_count=len(nodes),
            file_count=len(model_paths),distinct_artifact_count=len(hashes),quotient_edges=len(edges),input_contract=[i['shape'] for i in graph['inputs']],
            output_contract=[o['shape'] for o in graph['outputs']],task=task_label(model_paths[0]),
            models=[dict(path=p.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in model_paths],
            grouping='contiguous ONNX topological ranges; only observed cross-range tensor edges are drawn',
            candidate=any('/candidates/' in p.as_posix() or '/single-palm-v001/' in p.as_posix() for p in model_paths)))
    (out/'case4-onnx-model-catalog.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # The inventory is JSON only; do not create a model-catalog diagram.
    return manifest


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.cwd())
    print(json.dumps(build(p.parse_args().root),ensure_ascii=False,indent=2))

"""Compare ONNX files using full operator-order and output-shape fingerprints.

Fingerprint equality only groups candidates for review. It does not prove equal
weights, preprocessing, model semantics or admission status.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from onnx_graph import extract


def fingerprint(graph):
    signature=[[(n['op'],len(n['inputs']),len(n['outputs'])) for n in graph['nodes']],
               [o['shape'] for o in graph['outputs']]]
    return hashlib.sha256(json.dumps(signature,separators=(',',':')).encode()).hexdigest()


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.cwd());a=p.parse_args()
    root=a.root.resolve();groups={}
    for path in sorted((root/'samples/case4/models').rglob('*.onnx')):
        graph=extract(path);fp=fingerprint(graph)
        item=dict(path=path.relative_to(root).as_posix(),sha256=graph['onnx_sha256'],nodes=len(graph['nodes']),outputs=[o['shape'] for o in graph['outputs']])
        groups.setdefault(fp,[]).append(item)
    result=[dict(topology_sha256=k,models=v) for k,v in sorted(groups.items())]
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__': raise SystemExit(main())

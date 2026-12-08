"""Model-independent, static ONNX graph evidence. No inference or weight export."""
import collections
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def dims(value):
    return [d.dim_value if d.HasField('dim_value') else d.dim_param or None
            for d in value.type.tensor_type.shape.dim]


def extract(path):
    import onnx
    path=Path(path)
    model=onnx.load(path,load_external_data=False)
    onnx.checker.check_model(model)
    try:
        inferred=onnx.shape_inference.infer_shapes(model)
    except onnx.shape_inference.InferenceError:
        inferred=model
    shapes={v.name:dims(v) for v in [*inferred.graph.input,*inferred.graph.value_info,*inferred.graph.output]}
    producers={tensor:i for i,node in enumerate(model.graph.node) for tensor in node.output}
    nodes=[];edges=[]
    for i,node in enumerate(model.graph.node):
        nodes.append(dict(id=i,name=node.name,op=node.op_type,inputs=list(node.input),
                          outputs=list(node.output),output_shapes=[shapes.get(t) for t in node.output]))
        for port,tensor in enumerate(node.input):
            if tensor in producers:
                edges.append(dict(source=producers[tensor],target=i,tensor=tensor,target_port=port))
    return dict(onnx_sha256=sha(path),nodes=nodes,edges=edges,
                inputs=[dict(name=v.name,shape=dims(v)) for v in model.graph.input],
                outputs=[dict(name=v.name,shape=dims(v)) for v in model.graph.output],
                operators=dict(collections.Counter(n.op_type for n in model.graph.node)))

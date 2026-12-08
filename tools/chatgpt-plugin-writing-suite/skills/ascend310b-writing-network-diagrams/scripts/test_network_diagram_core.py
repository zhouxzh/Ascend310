"""Case-independent CLI, ONNX extraction and port-validation tests."""
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import diagram
from graphviz_renderer import make_dot, validate_layout
from onnx_graph import extract


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.nodes={
            'input':dict(x=100,y=220,w=160,h=52,label='Input',role='backbone',module=None),
            'encoder':dict(x=100,y=140,w=160,h=52,label='Encoder',role='backbone',module='encoder'),
            'embedding':dict(x=100,y=60,w=160,h=52,label='Embedding',role='output',module='embedding')}
        self.routes=[dict(source='input',target='encoder',tailport='s',headport='n',points=[(100,194),(100,166)],kind='main'),
                     dict(source='encoder',target='embedding',tailport='s',headport='n',points=[(100,114),(100,86)],kind='main')]
        self.summary={'edges':[dict(source='encoder',target='embedding')]}

    def test_model_independent_render_source(self):
        validate_layout(self.nodes,self.routes,self.summary)
        dot=make_dot(self.nodes,self.routes)
        self.assertIn('digraph Network {',dot)
        self.assertEqual(dot.count('headport='),2)
        self.assertNotIn('case4',dot)

    def test_non_midpoint_and_obstacle_rejected(self):
        routes=copy.deepcopy(self.routes);routes[0]['points'][0]=(101,194)
        with self.assertRaisesRegex(ValueError,'Non-midpoint'): validate_layout(self.nodes,routes,self.summary)
        self.nodes['obstacle']=dict(x=100,y=180,w=10,h=10,label='X',role='label',module=None)
        with self.assertRaisesRegex(ValueError,'crosses obstacle'): validate_layout(self.nodes,self.routes,self.summary)


class DiscoveryTests(unittest.TestCase):
    def test_registered_models_have_resolvable_entrypoints(self):
        for adapter in diagram.adapters():
            for model in adapter['models']:
                directory,command=diagram.render_command(adapter['id'],model,Path.cwd())
                self.assertTrue(Path(command[2]).is_file())
                self.assertTrue(Path(command[2]).is_relative_to(directory))

    def test_adapter_traversal_rejected(self):
        with self.assertRaises(ValueError): diagram.read_adapter('../outside')

    def test_extension_is_discovered_without_changing_dispatcher(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); adapter=root/'demo';adapter.mkdir()
            (adapter/'model.py').write_text('raise RuntimeError("must not execute during dry-run")\n',encoding='utf-8')
            config=dict(schema_version=1,id='demo',models={'classifier':{'entrypoint':'model.py','arguments':[]}})
            (adapter/'adapter.json').write_text(json.dumps(config),encoding='utf-8')
            with patch.object(diagram,'ADAPTER_ROOT',root):
                self.assertEqual(diagram.adapters()[0]['id'],'demo')
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(diagram.main(['render','--adapter','demo','--model','classifier','--dry-run']),0)
                self.assertEqual(json.loads(output.getvalue())['model'],'classifier')
                config['models']['classifier']['entrypoint']='../../outside.py'
                (adapter/'adapter.json').write_text(json.dumps(config),encoding='utf-8')
                with self.assertRaises(ValueError): diagram.read_adapter('demo')


class ExtractionTests(unittest.TestCase):
    def test_small_onnx_without_any_case_adapter(self):
        import onnx
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'toy.onnx'
            graph=onnx.helper.make_graph([onnx.helper.make_node('Relu',['x'],['y'],name='activation')],
                  'toy',[onnx.helper.make_tensor_value_info('x',onnx.TensorProto.FLOAT,[1,3])],
                  [onnx.helper.make_tensor_value_info('y',onnx.TensorProto.FLOAT,[1,3])])
            onnx.save(onnx.helper.make_model(graph),path)
            result=extract(path)
            self.assertEqual(result['onnx_sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(result['nodes'][0]['op'],'Relu')
            self.assertEqual(result['outputs'][0]['shape'],[1,3])
            self.assertEqual(result['edges'],[])


if __name__=='__main__': unittest.main()

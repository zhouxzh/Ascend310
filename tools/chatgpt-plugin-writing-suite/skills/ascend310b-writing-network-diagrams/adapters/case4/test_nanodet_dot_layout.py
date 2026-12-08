"""Focused regression checks for the single NanoDet figure under human review."""
import copy
import json
import unittest
from pathlib import Path

import nanodet_dot_layout as layout
import onnx_publication as pipeline

ROOT=Path(__file__).resolve().parents[5]


class NanoDetLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph=json.loads((ROOT/'src/experiment/img4/nanodet-onnx-nodes.json').read_text(encoding='utf-8'))
        cls.summary=pipeline.collapse(cls.graph,'nanodet')
        cls.nodes,cls.routes=layout.model_layout(cls.graph)

    def test_layout_midpoints_and_graph_evidence(self):
        layout.validate_layout(self.nodes,self.routes,self.summary)
        self.assertEqual(len(self.routes),24)
        heads=[self.nodes[f'h{i}'] for i in range(4)]
        self.assertEqual(len({n['y'] for n in heads}),1)
        self.assertEqual([n['x'] for n in heads],sorted(n['x'] for n in heads))
        neck=[self.nodes[k] for k in ('lateral','td1','td2','bu1','bu2','extra')]
        self.assertEqual(len({n['x'] for n in neck}),1)
        self.assertEqual([n['y'] for n in neck],sorted((n['y'] for n in neck),reverse=True))

    def test_tensor_labels_are_from_onnx(self):
        self.assertIn('80×80×24',self.nodes['stem']['label'])
        self.assertIn('[1, 34, 1600]',self.nodes['h0']['label'])
        self.assertIn('[1, 34, 25]',self.nodes['h3']['label'])
        self.assertIn('[1, 2125, 34]',self.nodes['pack']['label'])

    def test_non_midpoint_endpoint_rejected(self):
        routes=copy.deepcopy(self.routes)
        routes[0]['points'][0]=(101,routes[0]['points'][0][1])
        with self.assertRaisesRegex(ValueError,'Non-midpoint'): layout.validate_layout(self.nodes,routes,self.summary)

    def test_wrong_topology_rejected(self):
        with self.assertRaisesRegex(ValueError,'Topology differs'):
            layout.validate_layout(self.nodes,self.routes[:-1],self.summary)

    def test_source_has_fixed_ports_and_no_detached_note(self):
        dot=layout.make_dot(self.nodes,self.routes)
        self.assertEqual(dot.count(' -> '),24)
        self.assertEqual(dot.count('headport='),24)
        self.assertIn('lateral -> td1',dot)
        self.assertNotIn('note [',dot)
        self.assertNotIn('style=invis',dot)


if __name__=='__main__': unittest.main()

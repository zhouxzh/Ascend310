"""PicoDet-specific graph and geometry regressions; no NanoDet regeneration."""
import copy
import json
import unittest
from pathlib import Path

import onnx_publication as pipeline
import picodet_dot_layout as layout
from graphviz_renderer import make_dot, validate_layout

ROOT=Path(__file__).resolve().parents[5]


class PicoDetLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph=json.loads((ROOT/'src/experiment/img4/picodet-onnx-nodes.json').read_text(encoding='utf-8'))
        cls.summary=pipeline.collapse(cls.graph,'picodet')
        cls.nodes,cls.routes=layout.model_layout(cls.graph)

    def test_connectivity_and_midpoint_geometry(self):
        validate_layout(self.nodes,self.routes,self.summary)
        self.assertEqual(len(self.routes),22)
        heads=[self.nodes[f'h{i}'] for i in range(4)]
        self.assertEqual(len({n['y'] for n in heads}),1)
        self.assertEqual([n['x'] for n in heads],sorted(n['x'] for n in heads))
        for keys in [('input','stem','s2','s4','s8','s16','s32'),('lateral','td1','td2','bu1','bu2','extra')]:
            column=[self.nodes[k] for k in keys]
            self.assertEqual(len({n['x'] for n in column}),1)
            gaps=[a['y']-a['h']/2-b['y']-b['h']/2 for a,b in zip(column,column[1:])]
            self.assertEqual(set(gaps),{8})

    def test_shapes_and_separate_eight_outputs(self):
        self.assertIn('160×160×8',self.nodes['stem']['label'])
        self.assertIn('10×10×176',self.nodes['s32']['label'])
        for i in range(4):
            for output in (self.graph['outputs'][i],self.graph['outputs'][i+4]):
                tensor='['+','.join(map(str,output['shape']))+']'
                self.assertIn(tensor,self.nodes[f'h{i}']['label'])
        self.assertFalse(any(e['source'].startswith('h') for e in self.routes))
        self.assertFalse(any(e['target']=='outputs' for e in self.routes))

    def test_dot_uses_the_approved_fixed_port_style(self):
        dot=make_dot(self.nodes,self.routes,'PicoDet')
        self.assertIn('digraph PicoDet {',dot)
        self.assertEqual(dot.count('headport='),22)
        self.assertNotIn('style=invis',dot)
        self.assertNotIn('CSP-PAN',dot)
        self.assertNotIn('LCNet',dot)

    def test_bad_endpoints_and_missing_edges_rejected(self):
        bad=copy.deepcopy(self.routes)
        bad[0]['points'][0]=(101,bad[0]['points'][0][1])
        with self.assertRaisesRegex(ValueError,'Non-midpoint'): validate_layout(self.nodes,bad,self.summary)
        with self.assertRaisesRegex(ValueError,'Topology differs'): validate_layout(self.nodes,self.routes[:-1],self.summary)


if __name__=='__main__': unittest.main()

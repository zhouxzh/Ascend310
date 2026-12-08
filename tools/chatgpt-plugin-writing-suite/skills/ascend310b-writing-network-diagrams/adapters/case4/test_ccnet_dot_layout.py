"""CCNet ONNX partition, true two-level feature paths and rendering checks."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
import ccnet_dot_layout as layout
from graphviz_renderer import validate_layout

ROOT=Path(__file__).resolve().parents[5]


class CCNetLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph=json.loads((ROOT/'src/experiment/img4/ccnet-onnx-nodes.json').read_text(encoding='utf-8'))
        cls.summary=layout.collapse_ccnet(cls.graph)
        cls.nodes,cls.routes=layout.model_layout(cls.graph)

    def test_full_partition_and_cross_group_edge_preservation(self):
        modules=self.summary['modules']
        self.assertEqual(sorted(i for m in modules for i in m['node_ids']),list(range(527)))
        assignment={i:m['id'] for m in modules for i in m['node_ids']}
        original=[e for e in self.graph['edges'] if assignment[e['source']]!=assignment[e['target']]]
        recovered=[e for group in self.summary['edges'] for e in group['evidence']]+self.summary['parameter_edges']
        key=lambda e:(e['source'],e['target'],e['tensor'],e['target_port'])
        self.assertEqual(sorted(map(key,original)),sorted(map(key,recovered)))
        self.assertEqual(modules[0]['node_ids'],list(range(9)))

    def test_geometry_matches_actual_graph(self):
        validate_layout(self.nodes,self.routes,self.summary)
        self.assertEqual(len(self.routes),24)
        edges={(e['source'],e['target']) for e in self.routes}
        for i in range(1,4):
            self.assertIn((f'cb{i}_g1',f'cb{i}_g2'),edges)
            self.assertNotIn((f'cb{i}_c1',f'cb{i}_g2'),edges)
            self.assertIn((f'cb{i}_c1',f'cb{i}_flat'),edges)
            self.assertIn((f'cb{i}_c2',f'cb{i}_flat'),edges)

    def test_embedding_dimensions_and_graph_normalization(self):
        self.assertEqual(self.graph['inputs'][0]['shape'],['n',1,128,128])
        self.assertEqual(self.graph['outputs'][0]['shape'],['n',2048])
        self.assertEqual([self.graph['nodes'][i]['op'] for i in (523,524,525,526)],['Gemm','Gemm','ReduceL2','Div'])
        self.assertIn('13152 → 4096',self.nodes['fc']['label'])
        self.assertIn('4096 → 2048',self.nodes['fc1']['label'])
        self.assertIn('[1, 2048]',self.nodes['norm']['label'])
        for i,c in [(1,9),(2,36),(3,9)]:
            self.assertIn(f'64×64×{c}',self.nodes[f'cb{i}_g1']['label'])
            self.assertIn(f'32×32×{c}',self.nodes[f'cb{i}_g2']['label'])

    def test_unreviewed_asset_is_rejected(self):
        bad=copy.deepcopy(self.graph);bad['onnx_sha256']='0'*64
        with self.assertRaises(ValueError): layout.collapse_ccnet(bad)


if __name__=='__main__': unittest.main()

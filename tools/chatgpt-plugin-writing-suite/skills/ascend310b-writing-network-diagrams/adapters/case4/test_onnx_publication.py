import copy
import unittest
from pathlib import Path
import onnx_publication as pipeline

ROOT = Path(__file__).resolve().parents[5]


class EvidenceTests(unittest.TestCase):
    def check_family(self, family, rel, expected):
        source = ROOT / rel
        graph = pipeline.extract(source) if source.is_file() else __import__('json').loads((ROOT / 'src/experiment/img4' / (family + '-onnx-nodes.json')).read_text(encoding='utf-8'))
        summary = pipeline.collapse(graph, family)
        self.assertEqual(len(graph['nodes']), expected)
        ids = [i for g in summary['modules'] for i in g['node_ids']]
        self.assertEqual(sorted(ids), list(range(expected)))
        assignments = {i:g['id'] for g in summary['modules'] for i in g['node_ids']}
        original = {(e['source'],e['target'],e['tensor'],e['target_port']) for e in graph['edges'] if assignments[e['source']] != assignments[e['target']]}
        recovered = {(e['source'],e['target'],e['tensor'],e['target_port']) for edge in summary['edges'] for e in edge['evidence']}
        self.assertEqual(original, recovered)
        return graph

    def test_nanodet(self):
        graph = self.check_family('nanodet','samples/case4/models/onnx/nanodet-all-20261116/sweep/plus-m-320/plus-m-320.onnx',309)
        self.assertEqual(graph['outputs'][0]['shape'],[1,2125,34])

    def test_picodet(self):
        graph = self.check_family('picodet','samples/case4/models/onnx/picodet-v001/picodet-xs-320-seed-42/picodet-320x320.onnx',474)
        self.assertEqual(len(graph['outputs']),8)
        self.assertEqual([o['shape'][-1] for o in graph['outputs']],[2]*4+[32]*4)
        bad = copy.deepcopy(graph)
        bad['nodes'].pop()
        with self.assertRaises(ValueError): pipeline.collapse(bad,'picodet')


if __name__ == '__main__': unittest.main()

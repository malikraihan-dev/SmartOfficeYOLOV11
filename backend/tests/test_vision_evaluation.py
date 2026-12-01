"""Run with python -m unittest discover -s tests. No YOLO or real device startup."""
import ast
import json
from pathlib import Path
import tempfile
import unittest
from flask import Flask, request, jsonify
from database import Database

ROOT = Path(__file__).resolve().parents[1]


class VisionEvaluationPagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        app = Flask(__name__, root_path=str(ROOT))
        app.config['TESTING'] = True
        database = Database(str(Path(self.temp.name) / 'test.db'))
        database.initialize()
        self.ns = dict(app=app, request=request, jsonify=jsonify, json=json, db_read=database.read)
        tree = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'evaluation_summary']
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'app_routes', 'exec'), self.ns)
        for index in range(23):
            database.write("""INSERT INTO evaluation_samples
                (captured_at,predicted_count,confidence,activity,objects_json,image_file,actual_count)
                VALUES (?,?,?,?,?,?,?)""",
                (f'2026-11-30T10:{index:02d}:00+07:00', 1, 80.0, 'Aktif', '[]', f's{index}.jpg',
                 2 if index < 5 else None))
        self.client = app.test_client()

    def test_pending_pages_hold_ten_samples_and_report_totals(self):
        first = self.client.get('/api/evaluation').json
        self.assertEqual((first['status'], first['page'], first['per_page']), ('pending', 1, 10))
        self.assertEqual((first['total'], first['pages'], first['pending_count'], first['reviewed_samples']), (18, 2, 18, 5))
        self.assertEqual(len(first['samples']), 10)
        self.assertTrue(all(sample['actual_count'] is None for sample in first['samples']))
        second = self.client.get('/api/evaluation?page=2').json
        self.assertEqual(len(second['samples']), 8)
        self.assertFalse({s['id'] for s in first['samples']} & {s['id'] for s in second['samples']})

    def test_all_filter_and_out_of_range_page_is_clamped(self):
        data = self.client.get('/api/evaluation?status=all&page=99').json
        self.assertEqual((data['total'], data['pages'], data['page']), (23, 3, 3))
        self.assertEqual(len(data['samples']), 3)
        self.assertTrue(all(sample['actual_count'] == 2 for sample in data['samples']))

    def test_invalid_paging_falls_back_to_defaults(self):
        data = self.client.get('/api/evaluation?page=abc&per_page=500').json
        self.assertEqual((data['page'], data['per_page']), (1, 10))


if __name__ == '__main__':
    unittest.main()

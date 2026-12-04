import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qc_dataset.acquisition import acquire, page_url, validate_url
from qc_dataset.cli import build_parser
from qc_dataset.consensus import infer_answer_from_comment
from qc_dataset.db import open_db, stats, upsert_many
from qc_dataset.ingestion import import_files, iter_html
from qc_dataset.knowledge import bank_report, export_knowledge
from qc_dataset.models import Alternative, Comment, Question
from qc_dataset.parser import parse_file
from qc_dataset.quality import integrity_report
from qc_dataset.runtime import Checkpoint, atomic_json, exclusive_run

PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII='


def fixture(qid='Q9999999'):
    html = (ROOT / 'samples/qconcursos_2026_rendered_fixture.html').read_text(encoding='utf-8')
    html = html.replace('Q9999999', qid)
    html = html.replace('<div class="print-question-statement">',
                        f'<div class="print-question-associated-text">Texto-base <img src="{PNG}"></div><div class="print-question-statement">')
    return html


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.conn = open_db(self.root / 'questions.sqlite')
        self.assets = self.root / 'assets'
        self.source = self.root / 'page.html'
        self.source.write_text(fixture(), encoding='utf-8')

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ingest(self, files=None):
        return import_files(self.conn, files or [self.source], asset_dir=self.assets,
                            checkpoint=self.root / 'checkpoint.json', log=self.root / 'run.jsonl')

    def test_top_five_cli_defaults(self):
        parser = build_parser()
        for command in ('import-html', 'inspect-html'):
            self.assertEqual(parser.parse_args([command, 'source']).top_comments, 5)
        for command in ('acquire', 'browser-session'):
            args = parser.parse_args([command])
            self.assertFalse(hasattr(args, 'url'))
            self.assertEqual(args.func(args), 2)

    def test_qconcursos_browser_session_is_blocked(self):
        args = build_parser().parse_args(['browser-session'])
        self.assertEqual(args.func(args), 2)

    def test_discovery_excludes_resource_pages_and_directories(self):
        companion = self.root / 'page_files'
        companion.mkdir()
        (companion / 'noise.html').write_text('noise')
        (self.root / 'directory.html').mkdir()
        (self.root / 'saved_resource.html').write_text('noise')
        (self.root / 'OTHER.HTM').write_text('html')
        self.assertEqual(set(iter_html(self.root)), {self.source, self.root / 'OTHER.HTM'})
        self.assertEqual(list(iter_html(self.root / 'missing')), [])

    def test_checkpoint_reimport_dedup_assets_and_associated_text(self):
        self.assertEqual(self.ingest()['imported'], 1)
        self.assertEqual(self.ingest()['skipped'], 1)
        q = self.conn.execute('SELECT * FROM questions').fetchone()
        self.assertEqual(q['associated_text'], 'Texto-base')
        self.assertEqual(self.conn.execute('SELECT context FROM images').fetchone()[0], 'associated_text')
        self.assertTrue(integrity_report(self.conn, self.root)['ok'])
        image = next(self.assets.rglob('*.png'))
        image.unlink()
        self.assertEqual(self.ingest()['imported'], 1)
        self.assertEqual(stats(self.conn)['questions'], 1)
        self.assertTrue(image.is_file())

    def test_changed_html_and_companion_invalidate_checkpoint(self):
        self.ingest()
        self.source.write_text(fixture().replace('Explicação mais curtida.', 'Gabarito C.'), encoding='utf-8')
        self.assertEqual(self.ingest()['imported'], 1)
        directory = self.root / 'page_files'
        directory.mkdir()
        (directory / 'image.png').write_bytes(b'new')
        self.assertEqual(self.ingest()['imported'], 1)

    def test_failure_does_not_checkpoint_and_later_file_continues(self):
        missing = self.root / 'gone.html'
        result = self.ingest([missing, self.source])
        self.assertEqual(result['failed'], 1)
        self.assertEqual(result['imported'], 1)
        data = json.loads((self.root / 'checkpoint.json').read_text(encoding='utf-8'))
        self.assertNotIn(str(missing.resolve()), data['completed'])

    def test_corrupt_state_is_preserved(self):
        path = self.root / 'state.json'
        path.write_text('{broken', encoding='utf-8')
        with self.assertRaises(ValueError):
            Checkpoint(path, {})
        self.assertEqual(path.read_text(), '{broken')

    def test_configuration_change_rejected(self):
        self.ingest()
        with self.assertRaises(ValueError):
            import_files(self.conn, [self.source], asset_dir=self.assets, top_comments=2,
                         checkpoint=self.root / 'checkpoint.json', log=self.root / 'run.jsonl')

    def test_lock_prevents_concurrent_checkpoint(self):
        with exclusive_run(self.root / 'state'):
            with self.assertRaises(RuntimeError):
                with exclusive_run(self.root / 'state'):
                    pass
        self.assertFalse((self.root / 'state.lock').exists())

    def test_import_transaction_rolls_back(self):
        good = Question('Q1', statement='A', alternatives=[Alternative('A', 'a'), Alternative('B', 'b')])
        bad = Question('Q2', statement=None)
        with self.assertRaises(sqlite3.IntegrityError):
            upsert_many(self.conn, [good, bad])
        self.assertEqual(stats(self.conn)['questions'], 0)

    def test_comment_snapshot_and_official_separation(self):
        q = Question('Q1', statement='A', correct_answer='A', comments=[Comment('Gabarito C.', rank=1)])
        upsert_many(self.conn, [q])
        row = self.conn.execute('SELECT correct_answer,community_answer FROM questions').fetchone()
        self.assertEqual(tuple(row), ('A', 'C'))
        q.comments = []
        upsert_many(self.conn, [q])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM comments').fetchone()[0], 1)
        q.comments = [Comment('Gabarito B.', rank=1)]
        upsert_many(self.conn, [q])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM comments').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT community_answer FROM questions').fetchone()[0], 'B')

    def test_semantic_answer_extraction(self):
        self.assertEqual(infer_answer_from_comment('Fui de A, mas o gabarito preliminar veio C.')[0], 'C')
        self.assertEqual(infer_answer_from_comment('Gabarito C. A está errada. B está errada. E está errada.')[0], 'C')
        self.assertIsNone(infer_answer_from_comment('Não consegui resolver esta questão.')[0])

    def test_knowledge_documents_have_distinct_evidence(self):
        self.ingest()
        path = export_knowledge(self.conn, self.root / 'knowledge.jsonl')
        docs = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(docs[0]['metadata']['official_answer'], 'C')
        self.assertIn('Texto-base', docs[0]['text'])
        self.assertEqual(docs[1]['kind'], 'community_comment')
        self.assertEqual(docs[1]['metadata']['question_id'], 'Q9999999')
        self.assertEqual(len({d['document_id'] for d in docs}), len(docs))

    def test_report_denominator_and_unknown_error(self):
        q1 = Question('Q1', board='VUNESP', discipline='Direito', topics=['X', 'Y'])
        q2 = Question('Q2', board='VUNESP', discipline='Direito', topics=['X'])
        q3 = Question('Q3', board='FGV', discipline='Direito', topics=['Y'])
        upsert_many(self.conn, [q1, q2, q3])
        report = bank_report(self.conn, 'VUNESP')
        self.assertEqual(report['questions'], 2)
        self.assertEqual([g['incidence_pct'] for g in report['topics']], [100.0, 50.0])
        self.assertIsNone(report['topics'][0]['personal_error_rate'])

    def test_asset_tamper_detected(self):
        self.ingest()
        next(self.assets.rglob('*.png')).write_bytes(b'tampered')
        self.assertEqual(integrity_report(self.conn, self.root)['issues'][0]['kind'], 'asset_hash')

    def test_incomplete_recapture_keeps_preserved_asset(self):
        from qc_dataset.models import ImageAsset
        self.ingest()
        original = self.conn.execute('SELECT url,local_path,sha256 FROM images').fetchone()
        q = Question('Q9999999', statement='x', images=[ImageAsset(original['url'])])
        upsert_many(self.conn, [q])
        updated = self.conn.execute('SELECT local_path,sha256 FROM images').fetchone()
        self.assertEqual(tuple(updated), (original['local_path'], original['sha256']))

    def test_url_validation_and_pagination(self):
        for url in ('http://www.qconcursos.com', 'https://qconcursos.com.evil.test', 'https://user:pass@qconcursos.com'):
            with self.assertRaises(ValueError):
                validate_url(url)
        self.assertEqual(page_url('https://www.qconcursos.com/questoes?x=1&page=9', 2),
                         'https://www.qconcursos.com/questoes?x=1&page=2')

    def test_qconcursos_acquisition_is_blocked_before_browser_or_database_access(self):
        driver = Mock()
        before = stats(self.conn)
        with self.assertRaisesRegex(PermissionError, 'autorização escrita'):
            acquire(self.conn, url='https://www.qconcursos.com/questoes', profile=self.root / 'profile',
                    out_dir=self.root / 'captures', checkpoint=self.root / 'capture.json',
                    asset_dir=self.assets, log=self.root / 'capture-log.jsonl',
                    browser_factory=lambda _: driver)
        driver.assert_not_called()
        self.assertEqual(stats(self.conn), before)
        self.assertFalse((self.root / 'capture.json').exists())


if __name__ == '__main__':
    unittest.main()

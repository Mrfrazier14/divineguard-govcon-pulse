import sqlite3
import tempfile
import unittest
from pathlib import Path
from pulse.store import Store

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(':memory:')
        self.addCleanup(self.store.close)

    def test_default_imported(self):
        self.store.add("Example ' quoted", 'https://sam.gov/example')
        self.assertEqual(self.store.list()[0]['stage'], 'Imported')

    def test_reject_invalid_source(self):
        for url in ('http://sam.gov', 'javascript:alert(1)', 'https://key:secret@sam.gov'):
            with self.assertRaises(ValueError):
                self.store.add('Example', url)

    def test_claim_requires_evidence(self):
        key = self.store.add('Example', 'https://sam.gov/example')
        with self.assertRaises(ValueError):
            self.store.update_stage(key, 'Awarded')
        self.assertEqual(self.store.list()[0]['stage'], 'Imported')
        self.store.update_stage(key, 'Awarded', 'https://sam.gov/evidence')
        self.assertEqual(self.store.list()[0]['evidence_url'], 'https://sam.gov/evidence')

    def test_unknown_record_and_stage(self):
        with self.assertRaises(KeyError):
            self.store.update_stage('missing', 'Watching')
        with self.assertRaises(ValueError):
            self.store.update_stage('missing', 'Won')

    def test_history_preserves_prior_evidence_and_ignores_rejected_updates(self):
        key = self.store.add('Example', 'https://sam.gov/example')
        self.store.add('Other opportunity', 'https://sam.gov/other')
        with self.assertRaises(ValueError):
            self.store.update_stage(key, 'Submitted')
        self.store.update_stage(key, 'Submitted', 'https://sam.gov/submission')
        self.store.update_stage(key, 'Awarded', 'https://sam.gov/award')
        history = self.store.history(key)
        self.assertEqual([row['stage'] for row in history], ['Imported', 'Submitted', 'Awarded'])
        self.assertEqual(history[1]['evidence_url'], 'https://sam.gov/submission')
        self.assertTrue(all(row['recorded_at'].endswith('Z') for row in history))
        with self.assertRaises(KeyError):
            self.store.history('missing')

    def test_migrates_existing_database_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'pulse.db'
            db = sqlite3.connect(path)
            with db:
                db.execute(
                    'CREATE TABLE opportunities (id TEXT PRIMARY KEY, title TEXT NOT NULL, '
                    'source_url TEXT NOT NULL, stage TEXT NOT NULL, evidence_url TEXT)'
                )
                db.execute(
                    'INSERT INTO opportunities VALUES (?, ?, ?, ?, ?)',
                    ('legacy', 'Example', 'https://sam.gov/example', 'Submitted', 'https://sam.gov/receipt'),
                )
            db.close()

            store = Store(path)
            try:
                self.assertEqual(store.list()[0]['id'], 'legacy')
                store.update_stage('legacy', 'Passed')
            finally:
                store.close()

            store = Store(path)
            try:
                baseline, update = store.history('legacy')
                self.assertEqual(baseline['stage'], 'Submitted')
                self.assertEqual(baseline['evidence_url'], 'https://sam.gov/receipt')
                self.assertIsNone(baseline['recorded_at'])
                self.assertEqual(update['stage'], 'Passed')
                self.assertIsNotNone(update['recorded_at'])
            finally:
                store.close()

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'nested' / 'pulse.db'
            store = Store(path)
            key = store.add('Sample', 'https://sam.gov/example')
            store.close()
            reopened = Store(path)
            try:
                self.assertEqual(reopened.list()[0]['id'], key)
            finally:
                reopened.close()

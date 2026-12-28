import sqlite3
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

STAGES = ('Imported', 'Watching', 'Drafting', 'Submitted', 'Received', 'Awarded', 'Paid', 'Passed')

def source_url(value):
    parsed = urlparse(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('A valid HTTPS source URL without credentials is required')
    return value

class Store:
    def __init__(self, path):
        if str(path) != ':memory:':
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        try:
            self._initialize()
        except sqlite3.Error:
            self.db.close()
            raise

    def _initialize(self):
        if self.db.execute('PRAGMA user_version').fetchone()[0] >= 1:
            return
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute('PRAGMA user_version').fetchone()[0] >= 1:
                return
            self.db.execute(
                'CREATE TABLE IF NOT EXISTS opportunities ('
                'id TEXT PRIMARY KEY, title TEXT NOT NULL, source_url TEXT NOT NULL, '
                'stage TEXT NOT NULL, evidence_url TEXT)'
            )
            self.db.execute(
                'CREATE TABLE stage_history ('
                'event_id INTEGER PRIMARY KEY, opportunity_id TEXT NOT NULL, '
                'stage TEXT NOT NULL, evidence_url TEXT, recorded_at TEXT)'
            )
            self.db.execute(
                'CREATE INDEX stage_history_opportunity ON stage_history (opportunity_id, event_id)'
            )
            self.db.execute(
                'INSERT INTO stage_history (opportunity_id, stage, evidence_url) '
                'SELECT id, stage, evidence_url FROM opportunities ORDER BY rowid'
            )
            self.db.execute('PRAGMA user_version = 1')

    def _record_stage(self, key, stage, evidence):
        self.db.execute(
            "INSERT INTO stage_history (opportunity_id, stage, evidence_url, recorded_at) "
            "VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
            (key, stage, evidence),
        )

    def close(self):
        self.db.close()

    def add(self, title, url):
        if not isinstance(title, str) or not title.strip() or len(title) > 500:
            raise ValueError('Title must contain 1-500 characters')
        key = str(uuid4())
        with self.db:
            self.db.execute('INSERT INTO opportunities VALUES (?, ?, ?, ?, ?)', (key, title.strip(), source_url(url), 'Imported', None))
            self._record_stage(key, 'Imported', None)
        return key

    def update_stage(self, key, stage, evidence=None):
        if stage not in STAGES:
            raise ValueError('Unknown stage')
        if stage in ('Submitted', 'Received', 'Awarded', 'Paid') and not evidence:
            raise ValueError('This stage requires an evidence link; a link is not independent verification')
        if evidence:
            source_url(evidence)
        with self.db:
            cursor = self.db.execute('UPDATE opportunities SET stage=?, evidence_url=? WHERE id=?', (stage, evidence, key))
            if cursor.rowcount != 1:
                raise KeyError(key)
            self._record_stage(key, stage, evidence)

    def history(self, key):
        rows = self.db.execute(
            'SELECT event_id, stage, evidence_url, recorded_at FROM stage_history '
            'WHERE opportunity_id = ? ORDER BY event_id',
            (key,),
        ).fetchall()
        if not rows:
            raise KeyError(key)
        return [dict(row) for row in rows]

    def list(self):
        return [dict(row) for row in self.db.execute('SELECT * FROM opportunities ORDER BY rowid')]

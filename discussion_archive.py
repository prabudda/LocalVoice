"""Discussion-only records. Personal chat never reads these tables."""
from datetime import datetime
import json
from uuid import uuid4
from memory_store import protect
import discussion_markdown


class Archive:
    def __init__(self, memory):
        self.memory = memory
        with memory.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS discussions (session TEXT, payload BLOB)')
            db.execute('CREATE INDEX IF NOT EXISTS discussion_id ON discussions(session)')

    def start(self, panel):
        key = uuid4().hex
        names = list(zip(panel.names, panel.models))
        if panel.moderator:
            names.append(('Moderator', panel.moderator))
        self.add(key, 'Topic', panel.topic)
        self.add(key, 'Panel', ', '.join(f'{name} ({model})' for name, model in names)
                 + f' · {panel.lang} · ' + ('Voice' if panel.voice else 'Text only') + ' · ' + (f'{panel.minutes} min' if panel.minutes else 'Open-ended'))
        return key

    def add(self, key, label, text):
        row = [datetime.now().isoformat(' ', timespec='seconds'), label, text]
        with self.memory.db() as db:
            db.execute('INSERT INTO discussions VALUES (?,?)', (key, protect(json.dumps(row).encode())))

    def sessions(self):
        with self.memory.db() as db:
            rows = db.execute('SELECT session,payload FROM discussions WHERE rowid IN '
                              '(SELECT min(rowid) FROM discussions GROUP BY session) ORDER BY rowid DESC')
            return [(key, *json.loads(protect(blob, True))) for key, blob in rows]

    def read(self, key):
        with self.memory.db() as db:
            return [json.loads(protect(blob, True)) for blob, in db.execute(
                'SELECT payload FROM discussions WHERE session=? ORDER BY rowid', (key,))]

    def export(self, key, folder):
        return discussion_markdown.export(self.read(key), folder)

    def delete(self, key):
        with self.memory.db() as db:
            db.execute('DELETE FROM discussions WHERE session=?', (key,))

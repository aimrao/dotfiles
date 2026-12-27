from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3,sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'claude/vault'))
from export import export,clean

class Vault(unittest.TestCase):
    def test_local_sources_and_duplicates(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            db=root/'input.db'
            note=root/'note.md'
            note.write_text('# Shared chat memory\n<!-- cm:original -->\n')
            c=sqlite3.connect(db)
            c.executescript("""
            create table sdk_sessions(id,platform_source,memory_session_id);
            create table session_summaries(id,project,created_at,created_at_epoch,learned,completed,memory_session_id);
            create table observations(id,project,created_at,created_at_epoch,type,title,memory_session_id);
            insert into sdk_sessions values (1,'claude','a'),(2,'codex','b'),(3,'antigravity-cli','c');
            insert into session_summaries values
             (1,'alpha','2026-12-25',100,'Verified the storage policy','password: do not store','a'),
             (2,'alpha','2026-12-26',200,'Verified the storage policy','Checked the queue limit','b');
            insert into observations values
             (1,'alpha','2026-12-24',90,'discovery','Superseded draft','a'),
             (2,'alpha','2026-12-26',9999999999999,'decision','Approved the staging deadline','c'),
             (3,'vault-bridge-check','2026-12-26',9999999999999,'decision','Excluded synthetic fixture','c');
            """)
            c.close()
            self.assertEqual(export(db,note,root/'state'),3)
            text=note.read_text()
            self.assertEqual(text.count('Verified the storage policy'),1)
            self.assertIn('Antigravity',text)
            for value in ('Superseded','password','Excluded'):
                self.assertNotIn(value,text)
            self.assertEqual(export(db,note,root/'state'),0)
            self.assertEqual(note.read_text(),text)

    def test_sensitive_fields_are_skipped(self):
        for value in ('api key: test value','<private>exclude</private>','user: literal prompt','/home/example/private.txt'):
            self.assertFalse(clean(value))

    def test_local_fact_wrapper(self):
        self.assertEqual(clean('<fact>Verified the storage policy</fact>'),'Verified the storage policy')
        for value in ('/home/example/private.txt','password: test value','<private>exclude</private>'):
            self.assertFalse(clean('<fact>'+value+'</fact>'))

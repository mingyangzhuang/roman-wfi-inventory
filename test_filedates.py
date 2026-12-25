from contextlib import closing
import unittest, json, tempfile
from pathlib import Path
from unittest.mock import patch
import sqlite3
import inventory as inv
import filedates as f
from test_inventory import datum

class FileDateTest(unittest.TestCase):
    def test_manifest_retry(self):
        def row(n):
            return dict(dataset=n,filename=n+'_cal.asdf',access='PUBLIC',size=42)
        with patch('filedates.post',side_effect=[{'products':[row('a'),row('other')]},{'products':[row('b')]}]) as post:
            self.assertEqual(set(f.products(['a','b'])),{'a','b'})
            self.assertEqual(post.call_args.args[0]['dataset_ids'],['b'])
        with patch('filedates.post',return_value={'products':[]}):
            with self.assertRaisesRegex(ValueError,'missing-file'):
                f.products(['missing-file'])

    def test_rules(self):
        old=['2026-12-12',{'_cal.asdf':100}]
        for day,files,expected in [
            ('12',{'_cal.asdf':100},'Unchanged'),
            ('11',{'_cal.asdf':100},'Older'),
            ('13',{'_cal.asdf':100},'Reprocess'),
            ('13',{'_cal.asdf':100,'_cat.parquet':1},'Added products'),
            ('13',{'_cal.asdf':101,'_cat.parquet':1},'Reprocess + products')]:
            self.assertEqual(f.classify(old,'2026-12-'+day,files),expected)

    def test_increment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with closing(sqlite3.connect(root/'inventory.sqlite3')) as db, db:
                db.execute('create table exposures(k text primary key,t text,payload text)')
            x,y=datum(1),datum(2)
            for item in (x,y):item.update(filedate='2026-12-18T12:00:00',program_title='Test',ra=10,dec=20)
            row=inv.collapse([x,y])[0]
            row['scas']=[f'{i:02}' for i in range(1,19)]
            (root/'exposures.json').write_text(json.dumps([row]))
            def run(raw):
                with patch('filedates.manifests',side_effect=lambda names,c:{n:{'_cal.asdf':5} for n in names}):
                    f.update(root,inv.utc('2026-12-18'),inv.utc('2026-12-21'),raw)
                return json.loads((root/'exposures.json').read_text())[0]
            baseline=run([x,y])
            self.assertEqual(baseline['event'],'Baseline')
            self.assertEqual(baseline,run([x,y]))
            event=run([dict(x,filedate='2026-12-19T00:00:00')])
            self.assertEqual((event['event'],event['affected'],len(event['scas'])),('Reprocess',1,18))
            self.assertEqual(event,run([]))
            self.assertEqual(event,run([x]))
            (root/'exposures.json').write_text('[]')
            (root/'files.json.gz').unlink()
            with patch('filedates.hydrate',return_value={row['key']:{i['fileSetName']:i for i in [x,y]}}):
                self.assertEqual(run([x,y])['event'],'New observation')

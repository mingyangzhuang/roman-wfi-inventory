from contextlib import closing
from io import StringIO
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from inventory import main, utc, search, collapse, union, gaps, render

def datum(sca=1, seq=1, t='2026-12-14T11:00:00', archiveid=None):
    v='0101201001001001001'
    return dict(fileSetName=f'r{v}_{seq:04}_wfi{sca:02}_f158', visit_id=v, program=1012,
                program_category='COM', observation=1, exposure_start_time=t,
                optical_element='F158', exposure_type='WFI_IMAGE', guide_mode='WIM',
                productLevel='1, 2', pa_v3=220., ArchiveFileID=archiveid or f'{seq}-{sca}')

class InventoryTest(unittest.TestCase):
    a,b=utc('2026-12-14T11:00:00'),utc('2026-12-14T12:00:00')
    def test_empty_timeout_preserves_inventory(self):
        with TemporaryDirectory() as folder, patch('sys.stdout', new_callable=StringIO):
            out = Path(folder)
            def snapshot():
                with closing(sqlite3.connect(out / 'inventory.sqlite3')) as db:
                    return (db.execute('SELECT * FROM covered').fetchall(),
                            db.execute('SELECT * FROM exposures').fetchall(),
                            (out / 'exposures.json').read_bytes(),
                            (out / 'index.html').read_bytes())

            args = ['inventory', '--out', folder, '--start', self.a.isoformat(), '--end']
            with patch('sys.argv', args + [self.b.isoformat()]), patch('inventory.search', return_value=[datum()]):
                self.assertFalse(main())
            before = snapshot()
            self.assertEqual(len(before[1]), 1)
            # Refresh existing data and extend into previously uncovered time.
            with patch('sys.argv', args + ['2026-12-14T13:00Z']), patch('inventory.search', side_effect=TimeoutError()):
                with patch('sys.stderr', new_callable=StringIO) as errors:
                    self.assertTrue(main())
                self.assertIn('TimeoutError', errors.getvalue())
            self.assertEqual(snapshot(), before)

    def test_half_open(self):
        row=datum()
        self.assertEqual(search(self.a,self.b,lambda *_:[row,datum(seq=2,t='2026-12-14T12:00:00')]),[row])
    def test_split_on_timeout(self):
        def q(a,b,_):
            if (b-a).total_seconds()>1800:
                raise subprocess.TimeoutExpired('curl',35)
            return [datum(seq=2,t='2026-12-14T11:30:00')]
        self.assertEqual(len(search(self.a,self.b,q)),1)
    def test_pagination_and_repeat_guard(self):
        a,b=utc('2026-12-14T11:00'),utc('2026-12-14T11:15')
        with patch('inventory.PAGE',2):
            self.assertEqual(len(search(a,b,lambda a,b,n:[datum(seq=1),datum(seq=2)] if not n else [datum(seq=3)])),3)
            with self.assertRaises(ValueError):
                search(a,b,lambda *_:[datum(seq=1),datum(seq=2)])
    def test_scas_and_level_union(self):
        rs=[datum(sca=s) for s in range(1,19)]
        rs+=[dict(rs[0],productLevel='4')]
        solved=collapse(rs)
        self.assertEqual(len(solved),1)
        self.assertEqual(len(solved[0]['scas']),18)
        self.assertEqual(solved[0]['levels'],['1','2','4'])
        with self.assertRaises(ValueError):
            collapse([datum(),dict(datum(),optical_element='GRISM')])
    def test_coverage_and_html(self):
        self.assertEqual(union([('a','b'),('b','c'),('d','e')]),[('a','c'),('d','e')])
        self.assertEqual(gaps('a','f',[('b','c'),('c','d')]),[('a','b'),('d','f')])
        row=collapse([datum()])[0]
        html=render([row],[],('a','b'))
        self.assertIn('Roman WFI Public MAST Inventory',html)
        self.assertIn('1 programs · 1 visits · 1 exposures',html)
        self.assertIn('Gaps in latest requested window: a',html)




class PointingTest(unittest.TestCase):
    def test_wrap_group_and_dates(self):
        import json
        from pointings import build
        rows=[]
        cache={}
        for i,f in enumerate('F062 F087 F106 F129 F146 F158 F184 F213 F062'.split()):
            x=collapse([dict(datum(seq=i+1),optical_element=f)])[0]
            rows.append(x)
            cache[x['key']]=['Test',1 if i==8 else (359.99 if i%2 else .01),0]
        with TemporaryDirectory() as d:
            folder=Path(d)/'centers'
            folder.mkdir()
            (folder/'test.json').write_text(json.dumps(cache))
            programs,labels=build(rows,Path(d))
            self.assertEqual(len(set(labels)),2)
            self.assertEqual(programs[0][-1][0][3:6],[8,1,1])
            self.assertEqual(programs[0][-1][1][5],0)

    def test_schedule(self):
        from refresh import interval
        for day,expected in [
            ('2026-12-20','2026-12-17'),
            ('2026-12-21','2026-12-06'),
            ('2026-12-01','2026-10-13'),
            ('2027-01-01','2026-11-01'),
            ('2027-02-01','2026-12-01'),  # Monday and first of month
            ('2028-04-01','2028-02-01'),
        ]:
            self.assertEqual(interval(utc(day),'auto'),utc(expected))

    def test_field_preserves_groups(self):
        from pointings import fields
        rows=collapse([datum(seq=i) for i in (1,2,3)])
        groups=[[str(i),f'{a}°, +0°',1,1] for i,a in enumerate([359.8,.1,2])]
        programs,mapping=fields(([[1012,'Test','',groups]],['0','1','2']),rows)
        self.assertEqual(mapping['0'],mapping['1'])
        self.assertNotEqual(mapping['0'],mapping['2'])
        self.assertEqual(sum(x[3] for x in programs[0][-1]),3)

if __name__=='__main__':
    unittest.main()

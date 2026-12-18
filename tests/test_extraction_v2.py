import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strata.store import initialize
from strata.extract import ingest
from strata.parse import cad
from strata.validate.sequence import choose


class VersionTest(unittest.TestCase):
    def test_new_algorithm_keeps_previous_job_and_candidate(self):
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        initialize(db)
        f=dict(id='A',mine='M',split='dev',sha256='abc',path='sample.jpg')
        rows=[('L1','分层','1.00',{'depth':1,'thickness':1},{'box':[1,2,3,4]},'')]
        with patch('strata.extract.parse',return_value=rows):
            with patch('strata.extract.revision',return_value=('v1','a1')):
                self.assertEqual(ingest(db,f),1)
                self.assertEqual(ingest(db,f),0)
            with patch('strata.extract.revision',return_value=('v2','a2')):
                self.assertEqual(ingest(db,f),1)
                self.assertEqual(ingest(db,f),0)
        self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],2)
        self.assertEqual(db.execute('SELECT count(*) FROM candidates').fetchone()[0],2)
        self.assertEqual(db.execute('SELECT version FROM latest_candidates').fetchone()[0],'v2')
        db.close()


class CadTest(unittest.TestCase):
    def test_block_attribute_units_and_fault(self):
        import ezdxf
        doc=ezdxf.new()
        doc.units=4
        doc.layers.new('钻孔')
        block=doc.blocks.new('HOLE')
        block.add_circle((0,0),5,dxfattribs={'layer':'钻孔'})
        block.add_text('ZK1-1',dxfattribs={'insert':(5,2),'height':3})
        insert=doc.modelspace().add_blockref('HOLE',(1000,2000))
        insert.add_attrib('CODE','示例属性',(1003,2003),dxfattribs={'height':2})
        doc.modelspace().add_text('F1 H=2.5m∠45°')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test.dxf'
            doc.saveas(path)
            result=list(cad(path))
        circle=next(r for r in result if r[1]=='孔位圆')
        label=next(r for r in result if r[1]=='钻孔')
        fault=next(r for r in result if r[1]=='断层')
        self.assertEqual(circle[4]['xy_m'],[1,2])
        self.assertEqual(circle[4]['radius_m'],.005)
        self.assertEqual(label[4]['pair']['loc'],circle[0])
        self.assertEqual(fault[4]['throw_unit'],'m')
        self.assertEqual(fault[4]['throw'],'2.5')
        self.assertTrue(any(r[4]['entity']=='ATTRIB' for r in result))


class SequenceTest(unittest.TestCase):
    def test_optional_missing_layer_requires_observed_number(self):
        rows=[{'values':[10,10]}, {'values':[None,None],'supplementary':True,'vision':{'values':[12,2]}}, {'values':[15,3]}]
        self.assertEqual(choose(rows,visual=True),[(10,10),(12,2),(15,3)])
        self.assertEqual(choose(rows,visual=False),[(10,10),None,(15,3)])

"""版間比較の回帰試験。ROM、実機、ネットワークを使わない。"""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import frame_budget as fb


def sample(version, count=5):
    frames=[]
    for i in range(1,count+1):
        logic = 100 if i%3==1 else 101
        if version=='r4':
            logic+=3
        frames.append(dict(index=i,state=str(i),parts=dict(logic=logic,wait=20),
                           total=logic+20,published=int(i%2==1),skipped=int(i%2==0)))
    return dict(version=version,model='va',height=224,invincible=True,stage='2',
                binary=version[-1]*64,reason='試験',frames=frames,
                conditions=dict(clock=6000,period=102,first=1,keys='固定',sound='有効',draw='毎回'))


class Budget(unittest.TestCase):
    def test_intervals(self):
        result=fb.compare(sample('r3'),sample('r4'),5,2,1)
        self.assertEqual([b['last'] for b in result['blocks']],[2,4,5])
        w=result['all']
        m=w['base']['metrics']
        self.assertEqual((m['p95'],m['over60'],m['run60'],m['over_native']),(101,3,2,0))
        self.assertAlmostEqual(m['fps'],6000*5/603)
        self.assertAlmostEqual(m['display_fps'],6000*3/603)
        self.assertEqual(w['parts_delta']['logic'],3)
        self.assertEqual(w['focus'],['logic'])
        self.assertEqual(w['target']['metrics']['run_native'],5)

    def test_different(self):
        a,b=sample('r3'),sample('r4')
        b['frames'][2]['state']='別の場面'
        result=fb.compare(a,b,5,2,5)
        self.assertEqual((result['first_difference'],result['common']),(3,2))
        b['conditions']['keys']='別の入力'
        with self.assertRaises(ValueError):
            fb.compare(a,b,5,2,5)

    def test_invalid(self):
        for key,value in [('total',500),('published',-1),('index',2),('state','')]:
            record=sample('r3')
            record['frames'][0][key]=value
            with self.assertRaises(ValueError):
                fb.validate(record,sample('r3'))

    def test_cli(self):
        root=HERE.parent/'build'
        root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            d=Path(tmp)
            (d/'tools').mkdir()
            shutil.copy(HERE/'frame_budget.py',d/'tools')
            for version in ['r3','r4']:
                out=d/'saved'/version/'va'
                out.mkdir(parents=True)
                (out/'capture.json').write_text(json.dumps(sample(version,4000)))
            cmd=[sys.executable,'-I','tools/frame_budget.py','--records','saved',
                 '--versions','r3','r4','--stage','2','--models','va','--invincible']
            def run(*args):
                return subprocess.run(cmd+list(args),cwd=d,capture_output=True,text=True)
            result=run()
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('3001-4000',result.stdout)
            self.assertEqual(run('--frames','4001').returncode,2)
            self.assertEqual(run('--stage','3').returncode,1)


if __name__=='__main__':
    unittest.main()

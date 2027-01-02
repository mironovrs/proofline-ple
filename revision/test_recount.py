"""Small, invented receipts to check the release reconciliation."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import recount


def git_blob(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data,usedforsecurity=False).hexdigest()


class Receipts(unittest.TestCase):
    def test_receipt_must_describe_the_actual_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)
            out=base/'artifacts'
            out.mkdir()
            files={'app.py':'100644 '+git_blob(b'pass\n'),'test/in.py':'100755 '+git_blob(b'pass')}
            kit,git=recount.source_ids(files)
            (base/'trees.csv').write_text(f'actor,condition,source,tree\nM,default,trial,{git}\n')
            tasks={}
            census=['task,shared,initial']
            for i in range(24):
                k=f'exercise{i}'
                root=out/k
                destination=root/'files'
                destination.mkdir(parents=True)
                census.append(f'{k},1,0.625')
                raw=f'a small example {i}\n'.encode()
                body=('check.txt '+hashlib.sha256(raw).hexdigest()).encode()
                (destination/'check.txt').write_bytes(raw)
                (root/'final_message.md').write_bytes(body)
                tasks[k]=dict(ended='ok',tree=kit,reward=.625,files={'check.txt':git_blob(raw)},
                              final_message=git_blob(body))
            (base/'public_issue.csv').write_text('\n'.join(census)+'\n')
            def manifest():
                actor=dict(model_api='openai-compatible/ministral-8b',tree=kit,commit='trial',dirty=False,files=files)
                (out/'manifest.json').write_text(json.dumps(dict(harness=actor,tasks=tasks)))
            manifest()
            self.assertEqual(recount.delivery(out,base)['receipts'],24)
            original=files['app.py']
            files['app.py']='100755 '+git_blob(b'pass\n')
            manifest()
            with self.assertRaisesRegex(ValueError,'generation source'):recount.delivery(out,base)
            files['app.py']=original
            manifest()
            changed=b'late edit'
            (destination/'check.txt').write_bytes(changed)
            with self.assertRaisesRegex(ValueError,'blob identity'):recount.delivery(out,base)
            tasks[k]['files']['check.txt']=git_blob(changed)
            manifest()
            with self.assertRaisesRegex(ValueError,'receipt'):recount.delivery(out,base)

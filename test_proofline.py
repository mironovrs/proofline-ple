"""Offline regression tests. No model or benchmark credentials."""
import asyncio
import base64
import csv
import json
from pathlib import Path
import tempfile
import zipfile
import unittest
from unittest.mock import patch
import websockets
import engine
from harness import Proofline, differences
from probe import inspect
from quantities import compare
import serve
import taskbridge


def experiment(folder):
    cases = [
        ("ok.json",'{"force":4}',None),
        ("ok.py","print(1)",None),
        ("ok.csv","id,x\n1,4\n",None),
        ("ok.md","Measured load",None),
        ("empty.csv","", "empty"),
        ("broken.json","{", "syntax"),
        ("wrong.py","x=(", "syntax"),
        ("truncated.pdf","%PDF-1.6\n", "syntax"),
        ("bad.xlsx","plain text", "syntax"),
        ("bad.ifc","ISO-10303-21;", "syntax"),
        ("inf.json",'{"x":1e999}', "values"),
        ("nan.csv","id,x\n1,nan", "values"),
        ("ragged.csv","id,x\n1", "values"),
        ("changed.json",'{"x":1}', "stale"),
        ("changed.csv","id,x\n1,4", "stale"),
        ("unit.json",'{"force_kN":4000}', "wrong unit"),
    ]
    rows = []
    for name, data, fault in cases:
        p = Path(folder)/name
        row = [name, fault or "clean"]
        for level in range(5):
            p.write_text(data,encoding="utf8")
            old = {name:inspect(p,level)}
            if fault == "stale":
                p.write_text(data.replace("1","2"),encoding="utf8")
            rejected = not old[name]["ok"]
            if level == 4:
                rejected |= bool(differences(old,{name:inspect(p)}))
            row.append(int(rejected))
        rows.append(row)
    return rows


class TestFiles(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"delivery.zip"
            for name, ok in [("report.csv",True),("../report.csv",False),("/bad",False)]:
                with zipfile.ZipFile(p, "w") as z:
                    z.writestr(name,"item,quantity")
                self.assertEqual(inspect(p)["ok"],ok)
    def test_units(self):
        for val, u, target, v in [(12,"in",304.8,"mm"),(1,"kPa",1000,"Pa"),
                                  (3,"MW",3000,"kW"),(5,"A",5000,"mA"),
                                  (1,"US_gpm",0.0630901964,"L/s"),(-2,"ft",-609.6,"mm")]:
            self.assertTrue(compare(val,u,target,v,0,"source to schedule")["ok"])
            self.assertFalse(compare(val,u,target*1000,v,0,"source to schedule")["ok"])
        with self.assertRaises(ValueError):
            compare(2,"W",2,"Wh",0,"power")

    def test_ablation(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = experiment(folder)
            self.assertEqual([sum(r[i] for r in rows) for i in range(2,7)], [0,1,6,9,11])
            self.assertFalse(any(sum(r[2:]) for r in rows if r[1]=="clean"))
            self.assertEqual(rows[-1][-1],0)

    def test_missing(self):
        self.assertFalse(inspect("no-such-file-125.json")["ok"])


class Fake:
    instruction = "deliver a calculation"
    workdir = "/app"
    mcp_servers = []
    limits = {}
    final_message = ""
    digest = "a"
    exitcode = 0
    def time_left(self): return 1800
    async def log(self,*a): pass
    async def exec(self,command,timeout):
        if command.startswith('python3 -c '):
            return dict(exit_code=0,output=json.dumps({"/app/out.json":dict(ok=True,sha=self.digest,check="parsed")}))
        return dict(exit_code=self.exitcode,output="margin 1 mm")


class TestLoop(unittest.IsolatedAsyncioTestCase):
    async def test_old_output(self):
        target='/workspace/output/issued.zip'
        class Job(Fake):
            instruction='Deliver '+target+' with the requested revision.'
            workdir='/workspace'
            async def exec(self,command,timeout):
                if 'OPENING_ONLY=True' in command:
                    return dict(exit_code=0,output=json.dumps({target:dict(sha='a'*64,body='b'*64)}))
                if command.startswith('python3 -c '):
                    return dict(exit_code=0,output=json.dumps({target:dict(ok=True,sha='c'*64,
                                body='b'*64,check='reopened')}))
                return dict(exit_code=0,output='pressure test')
        a=Proofline(Job())
        await a.read_starting_state()
        self.assertIn('same extracted content',await a.verify([target],'readback'))
        self.assertIn('template',await a.audit())
        self.assertFalse(await a.audit())

    async def test_unit_repair(self):
        a = Proofline(Fake())
        args = dict(source=4000,source_unit="N",delivered=4000,delivered_unit="kN",
                    tolerance=.001,reference="sheet A to force_kN")
        self.assertFalse(json.loads(await a.run_tool("compare_units",args))["ok"])
        self.assertIn("unit differences",await a.audit())
        args["delivered"] = 4
        self.assertTrue(json.loads(await a.run_tool("compare_units",args))["ok"])
        self.assertFalse(a.mismatches)

    async def test_stale(self):
        session = Fake()
        a = Proofline(session)
        self.assertIn("stable",await a.verify(["out.json"],"check"))
        self.assertFalse(await a.audit())
        session.digest = "b"
        self.assertIn("Changed",await a.audit())
        session.exitcode = 1
        self.assertIn("failed",await a.verify(["out.json"],"check"))
        self.assertIn("failed",await a.audit())
        self.assertFalse(await a.audit())

    async def test_repair(self):
        a = Proofline(Fake())
        async def respond(**kwargs):
            reply = engine.Reply()
            reply.finish = "stop"
            reply.text = "done"
            if a.reviews and not a.attempts:
                reply.calls[0] = dict(id="1",name="verify_delivery",extra={},function_extra={},
                                     arguments=json.dumps(dict(paths=["out.json"],command="check")))
            return reply
        a.complete = respond
        self.assertEqual(await asyncio.wait_for(a.run(),3),"done")
        self.assertEqual(a.attempts,1)
        self.assertEqual(a.reviews,1)

    async def test_budget(self):
        a = Proofline(Fake())
        a.spent = a.limit
        self.assertTrue(a.exhausted())
        self.assertFalse(await a.audit())

    async def test_protocol(self):
        async def stub(agent,**kwargs):
            r = engine.Reply()
            r.finish = "stop"
            r.text = "delivered"
            if not agent.actions:
                r.calls[0] = dict(id="a",name="write_file",extra={},function_extra={},
                                  arguments=json.dumps(dict(path="result.txt",content="example")))
            return r
        async def connection(ws):
            await taskbridge._session(ws,serve.solve)
        with patch.object(Proofline,"complete",stub):
            async with websockets.serve(connection,"127.0.0.1",0) as server:
                port = server.sockets[0].getsockname()[1]
                async with websockets.connect(f"ws://127.0.0.1:{port}",proxy=None) as ws:
                    await ws.send(json.dumps(dict(type="task",protocol=1,instruction="save example",workdir="/app",limits={})))
                    seen = []
                    while True:
                        msg = json.loads(await asyncio.wait_for(ws.recv(),4))
                        if msg["type"]=="log": continue
                        seen.append(msg["type"])
                        if msg["type"]=="write_file":
                            self.assertEqual(base64.b64decode(msg["content_b64"]),b"example")
                            await ws.send(json.dumps(dict(type="result",id=msg["id"],ok=True,size=7)))
                        else:
                            self.assertEqual(msg.get("final_message"),"delivered")
                            break
                    self.assertEqual(seen,["write_file","done"])


if __name__=="__main__":
    unittest.main()

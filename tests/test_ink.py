import json
import math
from pathlib import Path
import tempfile
import unittest

from tooling.ink import encode, parse_ink, interpret
from tooling.reconcile import reconcile
from tooling.workbench import Workbench


def sketch(strokes):
    return {"schema_version":1,"stage":"freehand","note":"unknown scale","strokes":strokes}


class InkTests(unittest.TestCase):
    def test_line_and_circle(self):
        points=[[round(300+80*math.cos(i*math.tau/64)),round(200+80*math.sin(i*math.tau/64))] for i in range(65)]
        d=sketch([[[0,0],[50,50],[100,100]],points])
        candidate,svg=interpret(encode(d))
        self.assertEqual([e["type"] for e in candidate["entities"]],["line","circle"])
        self.assertEqual(candidate["units"],"unitless")
        self.assertIn("<circle",svg)
        self.assertEqual((candidate,svg),interpret(encode(d)))

    def test_bad_input(self):
        for points in ([[[0,0],[1001,0]]], [[[0,0],[0,0]]], [[[0,0],[1.2,0]]]):
            with self.assertRaises(ValueError):
                parse_ink(encode(sketch(points)))

    def test_save_reconcile_and_preserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"inputs").mkdir()
            workbench=Workbench(root)
            request={"workspace":"NEWIDEA","initial_note":"First sketch","ink":sketch([[[10,10],[100,50]]])}
            a=workbench.save_ink(request)
            self.assertEqual(a,workbench.save_ink(request))
            report=reconcile(root,128)["workspaces"][0]
            self.assertEqual(report["status"],"candidate")
            self.assertEqual(len(report["interpretations"]),1)
            path=next(p for p in report["interpretations"][0]["files"] if p.endswith("geometry.draft.json"))
            loaded=workbench.load("NEWIDEA",path)
            self.assertFalse(loaded["stale"])
            self.assertEqual(loaded["ir"]["units"],"unitless")
            self.assertEqual(len(loaded["ir"]["entities"]),1)
            from tooling.catalog import build
            self.assertIn(path,[c["path"] for c in build(root)["workspaces"][0]["choices"]])
            self.assertEqual(report,reconcile(root,128)["workspaces"][0])
            self.assertFalse((root/"inputs/NEWIDEA/output/accepted.json").exists())
            request["ink"]=sketch([[[15,15],[100,50]]])
            workbench.save_ink(request)
            b=reconcile(root,128)["workspaces"][0]
            self.assertNotEqual(report["revision"],b["revision"])
            self.assertEqual(len(b["interpretations"]),2)
            self.assertTrue((root/"inputs/NEWIDEA"/report["manifest"]).exists())


if __name__=="__main__":
    unittest.main()

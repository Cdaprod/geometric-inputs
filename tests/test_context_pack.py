import tempfile
from pathlib import Path
import unittest
from tooling.context_pack import build


class ContextTests(unittest.TestCase):
    def test_changed_journal_and_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=root/"inputs"/"CLIP"
            f.mkdir(parents=True)
            (f/"input.md").write_text("Keep scale unknown")
            a=build(root,"CLIP")
            (f/"new.svg").write_text("<svg/>")
            (f/"input.md").write_text("Keep scale unknown\nCorrection: preserve mounting interface.")
            b=build(root,"CLIP")
            self.assertNotEqual(a["context_sha256"],b["context_sha256"])
            self.assertEqual(b["references"][0]["path"],"new.svg")
            self.assertIn("Correction",b["journals"][0]["text"])
            self.assertTrue(b["contract"]["human_acceptance_required"])


if __name__=="__main__":
    unittest.main()

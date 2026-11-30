"""Real Chromium interaction tests for the local workbench (not a mocked UI)."""
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright, expect

from tooling.inputs import discover
from tooling.geometry_ir import context_hash, evidence_errors
from tooling.workbench import Workbench, handler_for, payload, sha


class BrowserTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "inputs" / "CLIP"
        folder.mkdir(parents=True)
        self.folder = folder
        for filename in ("index.html", "workbench.css", "workbench.js", "ink.js"):
            shutil.copyfile(Path(__file__).resolve().parents[1] / "inputs" / filename, self.root / "inputs" / filename)
        note = folder / "input.md"
        note.write_text("Reference journal\n")
        source = sha(note.read_bytes())
        ir = {"schema_version":1,"units":"mm","context_sha256":context_hash(discover(self.root)[0]["inputs"]),
              "entities":[{"id":"l","type":"line","start":[0,0],"end":[5,0],"confidence":1,"source":source}],
              "constraints":[],"unresolved":[]}
        (folder / "geometry.ir.json").write_bytes(payload(ir))
        self.server = ThreadingHTTPServer(("127.0.0.1",0), None)
        port = self.server.server_port
        self.server.RequestHandlerClass = handler_for(Workbench(self.root), "127.0.0.1", port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{port}/inputs/index.html"

    def test_edit_verify_save(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width":1280,"height":900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.url)
            expect(page.locator("#connection")).to_have_text("Local workbench")
            page.locator("#open").click()
            expect(page.locator("#title")).to_have_text("CLIP")
            expect(page.locator("#canvas .entity-shape")).to_have_count(1)
            field = page.locator("#fields input[type=number]").nth(2)
            field.fill("8")
            field.press("Tab")
            page.locator("#fields input:not([type=number]):not([type=checkbox])").fill("CUT")
            page.locator("#fields input:not([type=number]):not([type=checkbox])").press("Tab")
            page.locator("#note").fill("Extend this line and assign the CUT layer")
            page.locator("#ctype").select_option("horizontal")
            page.locator("#refa").select_option("l")
            page.locator("#addconstraint").click()
            page.locator("#check").click()
            expect(page.locator("#validation")).to_contain_text('"status": "verified"')
            expect(page.locator("#canvas .solved")).to_have_count(1)
            page.locator("#save").click()
            expect(page.locator("#status")).to_contain_text("Saved source proposal")
            saved = json.loads((self.folder/"geometry.ir.json").read_text())
            self.assertEqual(saved["entities"][0]["end"],[8,0])
            self.assertEqual(saved["entities"][0]["layer"],"CUT")
            self.assertEqual(saved["constraints"][0]["type"],"horizontal")
            self.assertFalse(evidence_errors(saved,discover(self.root)[0]["inputs"]))
            self.assertEqual(len(list(self.folder.glob("workbench-edit-*.json"))),1)
            self.assertFalse(errors)
            browser.close()

    def test_create_without_images_and_save(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width":1280,"height":900})
            page.goto(self.url)
            expect(page.locator("#connection")).to_have_text("Local workbench")
            page.locator("#create-tools summary").click()
            page.locator("#new-name").fill("cableguide")
            expect(page.locator("#new-name")).to_have_value("CABLEGUIDE")
            page.locator("#initial-note").fill("Explore a support without reference images.")
            page.locator("#create").click()
            expect(page.locator("#title")).to_have_text("CABLEGUIDE")
            folder=self.root/"inputs"/"CABLEGUIDE"
            self.assertTrue((folder/"input.md").exists())
            page.locator("#journal-tools summary").click()
            page.locator("#journal-entry").fill("## Revision\nStart with a simple circle.")
            page.locator("#append-note").click()
            expect(page.locator("#status")).to_contain_text("Journal appended")
            page.locator("#circle").click()
            page.locator("#note").fill("Concept circle; scale unknown.")
            page.locator("#save").click()
            expect(page.locator("#status")).to_contain_text("Saved source proposal")
            self.assertEqual(json.loads((folder/"geometry.ir.json").read_text())["units"],"unitless")
            self.assertIn("Start with a simple circle", (folder/"input.md").read_text())
            self.assertFalse((folder/"output").exists())
            browser.close()

    def test_ink_source_save_and_static_export(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":390,"height":844},has_touch=True)
            page.goto(self.url)
            expect(page.locator("#connection")).to_have_text("Local workbench")
            page.locator("#ink-target").fill("CLIP")
            pad=page.locator("#ink-pad")
            pad.scroll_into_view_if_needed()
            b=pad.bounding_box()
            page.mouse.move(b["x"]+40,b["y"]+40)
            page.mouse.down()
            page.mouse.move(b["x"]+150,b["y"]+80,steps=10)
            page.mouse.up()
            expect(page.locator("#ink-pad polyline")).to_have_count(1)
            page.locator("#ink-save").click()
            expect(page.locator("#ink-status")).to_contain_text("Saved source")
            self.assertEqual(len(list(self.folder.glob("*.ink.json"))),1)
            self.assertEqual(len(list(self.folder.glob("sketch-*.svg"))),1)
            page.goto((self.root/"inputs/index.html").as_uri())
            expect(page.locator("#connection")).to_have_text("Offline / file")
            page.locator("#ink-target").fill("NEWIDEA")
            pad=page.locator("#ink-pad")
            pad.scroll_into_view_if_needed()
            b=pad.bounding_box()
            page.mouse.move(b["x"]+30,b["y"]+30)
            page.mouse.down()
            page.mouse.move(b["x"]+120,b["y"]+70,steps=10)
            page.mouse.up()
            with page.expect_download() as event:
                page.locator("#ink-export").click()
            import zipfile
            with zipfile.ZipFile(event.value.path()) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(len(archive.namelist()),2)
                self.assertTrue(all(n.startswith("inputs/NEWIDEA/") for n in archive.namelist()))
            browser.close()

    def test_static_catalog_without_service(self):
        from tooling.catalog import files
        for name, content in files(self.root).items():
            (self.root/"inputs"/name).write_text(content, encoding="utf-8")
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":390,"height":844})
            page.goto((self.root/"inputs/index.html").as_uri())
            expect(page.locator("#connection")).to_have_text("Offline / file")
            expect(page.locator("#workspace")).to_have_value("CLIP")
            expect(page.locator("#line")).to_be_enabled()
            expect(page.locator("#notes")).to_contain_text("Reference journal")
            page.locator("#open").click()
            expect(page.locator("#title")).to_have_text("CLIP · offline draft")
            expect(page.locator("#canvas .entity-shape")).to_have_count(1)
            expect(page.locator("#save")).to_be_disabled()
            browser.close()

    def test_direct_curve_authoring(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":1280,"height":900})
            page.goto(self.url)
            expect(page.locator("#connection")).to_have_text("Local workbench")
            page.locator("#open").click()
            page.locator("#ellipse").click()
            page.locator("#spline").click()
            expect(page.locator("#canvas polyline.entity-shape")).to_have_count(2)
            page.locator("#note").fill("Add explicit analytic curve definitions.")
            page.locator("#check").click()
            expect(page.locator("#validation")).to_contain_text('"status": "verified"')
            expect(page.locator("#validation")).to_contain_text("direct_curves_not_constraint_solved")
            browser.close()

    def test_drag_and_offline_download(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport={"width":1280,"height":900})
            page.goto(self.url)
            expect(page.locator("#connection")).to_have_text("Local workbench")
            page.locator("#open").click()
            handle=page.locator('#canvas [data-port="end"]')
            expect(handle).to_be_visible()
            handle.scroll_into_view_if_needed()
            box=handle.bounding_box()
            x,y=box["x"]+box["width"]/2,box["y"]+box["height"]/2
            page.mouse.move(x,y); page.mouse.down(); page.mouse.move(x+30,y-12,steps=4); page.mouse.up()
            expect(page.locator("#dirty")).to_have_text("Unsaved draft")
            self.assertNotEqual(json.loads(page.locator("#raw").input_value())["entities"][0]["end"],[5,0])
            page.on("dialog",lambda dialog:dialog.accept())
            page.goto((self.root/"inputs/index.html").as_uri())
            expect(page.locator("#connection")).to_have_text("Offline / file")
            expect(page.locator("#offline-tools")).to_have_attribute("open", "")
            page.locator("#import").set_input_files(str(self.folder/"geometry.ir.json"))
            expect(page.locator("#title")).to_have_text("Offline draft")
            expect(page.locator("#save")).to_be_disabled()
            page.locator("#circle").click()
            with page.expect_download() as event:
                page.locator("#download").click()
            self.assertEqual(event.value.suggested_filename,"geometry.draft.json")
            browser.close()


if __name__ == "__main__":
    unittest.main()

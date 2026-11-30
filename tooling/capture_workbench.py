"""Capture an actual Chromium preview of the workbench with synthetic geometry."""
import argparse
import base64
import json
from pathlib import Path
import shutil
import tempfile
import threading
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright, expect
from tooling.geometry_ir import context_hash
from tooling.inputs import discover
from tooling.workbench import Workbench, handler_for, payload, sha

ROOT = Path(__file__).resolve().parents[1]


def capture(out):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = root / "inputs" / "DEMONSTRATION"
        folder.mkdir(parents=True)
        for filename in ("index.html", "workbench.css", "workbench.js"):
            shutil.copyfile(ROOT / "inputs" / filename, root / "inputs" / filename)
        note = folder / "input.md"
        note.write_text("# Synthetic preview\n\nRectangular plate with two equal-radius holes. Illustration only; not a user design.\n")
        ir = json.loads((ROOT / "tests/fixtures/workbench-profile.json").read_text())
        ir["context_sha256"] = context_hash(discover(root)[0]["inputs"])
        for x in ir["entities"] + ir["constraints"]:
            x["source"] = sha(note.read_bytes())
        (folder / "geometry.ir.json").write_bytes(payload(ir))
        server = ThreadingHTTPServer(("127.0.0.1",0), None)
        port = server.server_port
        server.RequestHandlerClass = handler_for(Workbench(root),"127.0.0.1",port)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width":1440,"height":1000}, device_scale_factor=1)
                page.goto(f"http://127.0.0.1:{port}/inputs/index.html")
                expect(page.locator("#connection")).to_have_text("Local workbench")
                page.locator("#open").click()
                expect(page.locator("#canvas .entity-shape")).to_have_count(6)
                page.locator("#create-tools summary").click()
                page.locator("#journal-tools summary").click()
                page.locator("#entity").select_option("holeleft")
                page.locator("#fit").click()
                page.locator("#note").fill("Example: preserve the mounting hole spacing.")
                out.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out),type="jpeg",quality=82,full_page=True,animations="disabled")
                browser.close()
        finally:
            server.shutdown()
            server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"docs/assets/workbench-preview.jpg")
    parser.add_argument("--emit-base64",action="store_true")
    args = parser.parse_args()
    capture(args.out)
    if args.emit_base64:
        data=base64.b64encode(args.out.read_bytes()).decode("ascii")
        for i in range(0,len(data),3000):
            print(f"PREVIEW_CHUNK {i//3000:04d} {data[i:i+3000]}")
        print(f"PREVIEW_END {len(data)}")


if __name__=="__main__":
    main()

"""Deterministic image-space controls; not dimensional or CAD inference."""
from __future__ import annotations
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import shutil

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps, __version__ as pillow_version
from tooling.inputs import file_hash

FORMATS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
UNSUPPORTED = {".heic", ".heif", ".raw", ".dng"}
cv2.setNumThreads(1)
cv2.ocl.setUseOpenCL(False)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def settings(size=1024):
    if not 32 <= size <= 4096:
        raise ValueError("size must be between 32 and 4096")
    return {"algorithm": "reference-controls-v1", "size": size,
            "implementation": file_hash(Path(__file__)),
            "versions": {"opencv": cv2.__version__, "numpy": np.__version__, "pillow": pillow_version},
            "color": "sRGB; alpha on white; untagged assumed sRGB"}


def normalize(raw, size=1024):
    settings(size)
    with Image.open(io.BytesIO(raw)) as original:
        if getattr(original, "n_frames", 1) != 1:
            raise ValueError("export a single image frame")
        if original.width * original.height > 40_000_000:
            raise ValueError("reference exceeds 40 megapixels")
        image = ImageOps.exif_transpose(original)
        alpha = image.convert("RGBA").getchannel("A")
        icc = image.info.get("icc_profile")
        if icc:
            color = image if image.mode in ("RGB", "CMYK", "LAB", "L") else image.convert("RGB")
            rgb = ImageCms.profileToProfile(color, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                            ImageCms.createProfile("sRGB"), outputMode="RGB")
        else:
            rgb = image.convert("RGB")
        white = Image.new("RGB", rgb.size, "white")
        white.paste(rgb, mask=alpha)
        w, h = white.size
        scale = size / max(w, h)
        return cv2.resize(np.asarray(white), (max(1, round(w * scale)), max(1, round(h * scale))),
                          interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)


def edges(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.createCLAHE(2.0, (8, 8)).apply(gray)
    gray = cv2.bilateralFilter(gray, 7, 50, 50)
    med = float(np.median(gray))
    return cv2.Canny(gray, max(1, int(.66 * med)), max(2, min(255, int(1.33 * med))))


def palette(rgb):
    pixels = cv2.resize(rgb, (64, 64), interpolation=cv2.INTER_AREA).reshape(-1, 3).astype(np.int32)
    bins = (pixels[:, 0] // 16) * 256 + (pixels[:, 1] // 16) * 16 + pixels[:, 2] // 16
    counts = np.bincount(bins, minlength=4096)
    order = sorted(np.flatnonzero(counts), key=lambda i: (-int(counts[i]), int(i)))[:5]
    return [{"rgb": np.rint(pixels[bins == i].mean(axis=0)).astype(int).tolist(),
             "fraction": float(counts[i] / len(pixels))} for i in order]


def chamfer(a, b):
    if a.shape != b.shape:
        raise ValueError("align images explicitly; implicit warping is not permitted")
    ea, eb = a > 0, b > 0
    if not ea.any() or not eb.any():
        raise ValueError("both images must contain edges")
    da = cv2.distanceTransform((~ea).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    db = cv2.distanceTransform((~eb).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return float((db[ea].mean() + da[eb].mean()) * .5 / math.hypot(*a.shape))


def gate(reference, generated, threshold, size=1024):
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("threshold must be finite and in [0,1]")
    score = chamfer(edges(normalize(reference.read_bytes(), size)), edges(normalize(generated.read_bytes(), size)))
    return {"score": score, "threshold": threshold, "pass": score <= threshold}


def verify(target, identity):
    manifest = target / "manifest.json"
    if target.is_symlink() or manifest.is_symlink():
        raise ValueError("unsafe cache path")
    record = json.loads(manifest.read_text())
    if record["identity"] != identity or set(record["files"]) != {"normalized.png", "edges.png"}:
        raise ValueError("invalid control cache identity")
    for name, sha in record["files"].items():
        path = target / name
        if path.is_symlink() or file_hash(path) != sha:
            raise ValueError(f"corrupt cache artifact: {path}")
    return manifest


def extract(reference, out, size=1024, expected_sha=None):
    raw = reference.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if expected_sha is not None and sha != expected_sha:
        raise ValueError("reference changed during reconciliation")
    identity = {"source_sha256": sha, "settings": settings(size)}
    target = out / digest(identity)
    if target.exists() or target.is_symlink():
        return verify(target, identity)
    rgb = normalize(raw, size)
    edge = edges(rgb)
    out.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".controls-", dir=out))
    try:
        for name, array in (("normalized.png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)), ("edges.png", edge)):
            if not cv2.imwrite(str(stage / name), array):
                raise OSError(f"cannot write {name}")
        record = {"schema_version": 1, "identity": identity, "shape_hw": list(rgb.shape[:2]),
                  "edge_fraction": float(np.count_nonzero(edge) / edge.size), "palette": palette(rgb),
                  "files": {name: file_hash(stage / name) for name in ("normalized.png", "edges.png")},
                  "limitations": "Image-space evidence only; not physical dimensions or CAD constraints"}
        (stage / "manifest.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        try:
            stage.rename(target)
        except OSError:
            if not target.exists():
                raise
        return verify(target, identity)
    finally:
        if stage.exists():
            shutil.rmtree(stage)

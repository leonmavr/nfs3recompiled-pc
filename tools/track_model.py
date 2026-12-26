"""A track's own models for the renderer (assets/objects/<folder>/<name>.nfm; thrashmodels.cpp, readModelFile): corners in
metres from the model's foot, triangles, and for a thing that falls to pieces the frames it goes through."""
import struct

import numpy as np


def write_model(path, corners, triangles, pictures, land=False, near=None, frames=(), seconds=0.0):
    """corners: x y z u v shade each (a land's u v: its normal's x and z); near: 1 for a triangle only drawn near by.
    land: 1 (True) a land, 2 light alone, added over the world (props.txt's "glow"): its shade is how strong."""
    v = np.asarray(corners, "<f4").reshape(-1, 6)
    t = np.asarray(triangles, "<u4").reshape(-1, 3)
    near = np.zeros(len(t), np.uint8) if near is None else np.asarray(near, np.uint8)
    far = float(np.linalg.norm(v[:, :3], axis=1).max())
    for f in frames:
        far = max(far, float(np.linalg.norm(np.asarray(f).reshape(-1, 3), axis=1).max()))
    order = np.argsort(near, kind="stable")
    names = b"".join(p.encode().ljust(48, b"\0") for p in (*pictures, "")[:2])
    assert len(names) == 96
    with open(path, "wb") as f:
        f.write(b"NFM2" + struct.pack("<4I3f", int(land), len(v), len(t), len(frames), seconds, far, float(v[:, 1].max())) + names)
        f.write(v.tobytes() + t[order].tobytes() + near[order].tobytes())
        for q in frames:
            f.write(np.asarray(q, "<f4").tobytes())

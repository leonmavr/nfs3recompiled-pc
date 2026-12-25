"""A model for the port's renderer (assets/trees/README.md, "nfs3-model 1"), made by a script: its corners and
triangles gathered in metres, written with its foot at 0, its height 1 and its reach 1, and drawn flat for the
card the game shows where the model is too far off."""
import numpy as np
from PIL import Image


class Mesh:
    def __init__(self):
        self.v, self.t, self.lod = [], [], []

    def corners(self, points, uv, shade):
        k = len(self.v)
        shade = np.broadcast_to(shade, len(points))
        self.v += [(*map(float, p), *map(float, q), float(s)) for p, q, s in zip(points, uv, shade)]
        return k

    def quad(self, points, uv, shade=1.0, near=False):
        k = self.corners(points, uv, shade)
        self.t += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
        self.lod += [int(near)] * 2

    def write(self, path, title, height, reach):
        with open(path, "w", encoding="utf-8") as f:
            f.write("nfs3-model 1\n# " + title + "\n")
            for x, y, z, u, v, s in self.v:
                f.write(f"v {x / reach:.5f} {y / height:.5f} {z / reach:.5f} {u:.5f} {v:.5f} {s:.3f}\n")
            for (a, b, c), near in zip(self.t, self.lod):
                f.write(f"t {a} {b} {c} {near}\n")

    def flat(self, picture, x0, x1, y0, y1, side, near=False):
        """Seen from its front (from -z), x0 to x1 across and y0 to y1 up, as a square RGBA picture."""
        S = side * 2
        tex = np.asarray(picture.convert("RGBA"), np.float32)
        th, tw = tex.shape[:2]
        rgb, alpha, depth = np.zeros((S, S, 3), np.float32), np.zeros((S, S), np.float32), np.full((S, S), 1e9, np.float32)
        v = np.array(self.v)
        X, Y = (v[:, 0] - x0) / (x1 - x0) * S, (y1 - v[:, 1]) / (y1 - y0) * S
        for (a, b, c), far in zip(self.t, self.lod):
            if far and not near:
                continue
            i = [a, b, c]
            px, py = X[i], Y[i]
            area = (px[1] - px[0]) * (py[2] - py[0]) - (px[2] - px[0]) * (py[1] - py[0])
            if abs(area) < 1e-6:
                continue
            ax, bx = max(0, int(px.min())), min(S, int(px.max()) + 1)
            ay, by = max(0, int(py.min())), min(S, int(py.max()) + 1)
            if ax >= bx or ay >= by:
                continue
            gx, gy = np.meshgrid(np.arange(ax, bx) + .5, np.arange(ay, by) + .5)
            w0 = ((px[1] - gx) * (py[2] - gy) - (px[2] - gx) * (py[1] - gy)) / area
            w1 = ((px[2] - gx) * (py[0] - gy) - (px[0] - gx) * (py[2] - gy)) / area
            w2 = 1 - w0 - w1
            q = w0[..., None] * v[a] + w1[..., None] * v[b] + w2[..., None] * v[c]
            t = tex[(q[..., 4] * th).astype(int) % th, (q[..., 3] * tw).astype(int) % tw]
            here = depth[ay:by, ax:bx]
            ok = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (t[..., 3] > 127) & (q[..., 2] < here)
            here[ok] = q[..., 2][ok]
            rgb[ay:by, ax:bx][ok] = (t[..., :3] * np.minimum(q[..., 5:6], 1.3))[ok]
            alpha[ay:by, ax:bx][ok] = 255
        # Its see-through texels hold the nearest colour, so that no dark edge shows round it.
        from scipy import ndimage
        near_ = ndimage.distance_transform_edt(alpha == 0, return_distances=False, return_indices=True)
        rgb = rgb[tuple(near_)]
        out = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha]).astype(np.uint8), "RGBA")
        return out.resize((side, side), Image.Resampling.BOX)

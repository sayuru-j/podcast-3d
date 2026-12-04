"""Scripted face rig for the Meshy characters (re-runnable on any re-export, T-pose, A-pose or seated).

How regions are found (no hand-picked vertex ids):
  1. Head frame from the rig: Head bone (up) + 'headfront' bone (forward), centre = mean of verts weighted to Head.
  2. A 220x220 ray-cast 'photo' of the face in that frame, in rest space: each pixel = surface point + baked
     base-colour texel (via the hit face's UVs).
  3. Eyes = clusters of bright, unsaturated texels (sclera) left/right of centre in the upper face band.
  4. Mouth line = scan the centre column below the eyes for the first dark run (moustache), then take the first lip
     groove in the geometry under it (surface normal flips from facing down to facing up); falls back to the
     moustache bottom, then to 1.2 x eye distance below the eyes.
Shape keys on <Tag>_Body: Half, Open (jaw rotation about a hinge behind the mouth), O, Wide, Smile (corners),
BrowUp, BrowFrown.  Extra skinned meshes that follow the Head bone: <Tag>_MouthCav (dark mouth with teeth that
opens with Half/Open/O/Wide) and <Tag>_LidL/R (skin-coloured lids, 'Blink').  All keys are driven by the
<Tag>_Root custom props (non-scripted SUM drivers -> safe with Python auto-run off)."""
import bpy, bmesh, math
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

KEYPROP = {"Half": "mouth_half", "Open": "mouth_open", "O": "mouth_o", "Wide": "mouth_wide", "Smile": "smile",
           "BrowUp": "brow_up", "BrowFrown": "brow_frown", "Blink": "blink"}
OVERRIDE = {}     # e.g. OVERRIDE["Hez"] = dict(mouth_dv=0.004) to nudge the detected mouth line (metres, + = up)

def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)

def _in_tri(p, a, b, c):
    from mathutils.geometry import intersect_point_tri
    n = (b - a).cross(c - a).normalized()
    return intersect_point_tri(p - n * n.dot(p - a), a, b, c) is not None

class Face:
    def __init__(self, tag, arm, body, N=220, half=0.2):
        self.tag, self.arm, self.body = tag, arm, body
        me = body.data
        # work in metric rest space (body.matrix_world: FBX cm/Y-up -> metres/Z-up); shape-key deltas go back via Mi
        self.M = body.matrix_world.copy(); self.Mi = self.M.inverted()
        self.V = np.array([self.M @ v.co for v in me.vertices])
        self.bvh = BVHTree.FromPolygons([tuple(v) for v in self.V], [tuple(p.vertices) for p in me.polygons])
        A = arm.matrix_world                                           # armature space -> world (rest, metres)
        hb = arm.data.bones["Head"]; fb = arm.data.bones.get("headfront")
        up = (A.to_3x3() @ (hb.tail_local - hb.head_local)).normalized()
        fwd = (A.to_3x3() @ (fb.tail_local - fb.head_local)).normalized() if fb else Vector((0, -1, 0))
        fwd = (fwd - up * fwd.dot(up)).normalized(); right = fwd.cross(up).normalized()   # character's left in image = -u
        self.F, self.U, self.R = fwd, up, right
        g = body.vertex_groups["Head"].index
        w = np.zeros(len(self.V))
        for v in me.vertices:
            for e in v.groups:
                if e.group == g: w[v.index] = e.weight
        self.hw = w
        self.C = Vector(self.V[w > 0.5].mean(0))
        self._texture()
        self._photo(N, half)

    def _texture(self):
        mat = self.body.data.materials[0]
        bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        lk = bsdf.inputs["Base Color"].links
        img = lk[0].from_node.image if lk and lk[0].from_node.type == 'TEX_IMAGE' else \
            next(n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and "base" in n.image.name.lower())
        W, H = img.size; px = np.empty(W * H * 4, np.float32); img.pixels.foreach_get(px)
        self.tex = px.reshape(H, W, 4)[:, :, :3]; self.TW, self.TH = W, H
        uvl = self.body.data.uv_layers.active.data
        self.uv = np.array([d.uv for d in uvl]); self.loop_start = [p.loop_start for p in self.body.data.polygons]
        self.poly_verts = [list(p.vertices) for p in self.body.data.polygons]

    def sample_uv(self, fi, p):
        vs = self.poly_verts[fi]; ls = self.loop_start[fi]
        P = [Vector(self.V[v]) for v in vs[:3]]
        if len(vs) == 4 and not _in_tri(p, *P):
            P = [Vector(self.V[v]) for v in (vs[0], vs[2], vs[3])]; idx = (0, 2, 3)
        else: idx = (0, 1, 2)
        # barycentric on the first triangle of the face (faces are tris/quads)
        from mathutils.geometry import barycentric_transform
        uv = barycentric_transform(p, P[0], P[1], P[2], *(Vector((*self.uv[ls + k], 0)) for k in idx))
        x = int(np.clip(uv.x % 1.0, 0, 0.9999) * self.TW); y = int(np.clip(uv.y % 1.0, 0, 0.9999) * self.TH)
        return self.tex[y, x]

    def surf(self, u, v, start=0.4):
        o = self.C + self.R * u + self.U * v + self.F * start
        hit = self.bvh.ray_cast(o, -self.F, 1.0)
        return hit if hit[0] is not None else (None, None, None, None)

    def _photo(self, N, half):
        self.N, self.half = N, half
        img = np.zeros((N, N, 3)); hitp = np.zeros((N, N), bool)
        self.pts = {}
        for j in range(N):
            v = half - 2 * half * (j + 0.5) / N
            for i in range(N):
                u = -half + 2 * half * (i + 0.5) / N
                p, n, fi, d = self.surf(u, v)
                if p is None: continue
                img[j, i] = self.sample_uv(fi, p); hitp[j, i] = True
        self.img, self.hit = img, hitp

    def uv_of(self, i, j): return (-self.half + 2 * self.half * (i + 0.5) / self.N, self.half - 2 * self.half * (j + 0.5) / self.N)

    def detect(self):
        img = self.img; N = self.N
        mx = img.max(2); mn = img.min(2); sat = (mx - mn) / np.maximum(mx, 1e-4)
        white = (mx > 0.66) & (sat < 0.2) & self.hit
        js, is_ = np.nonzero(white)
        uu = np.array([self.uv_of(i, j)[0] for i, j in zip(is_, js)]); vv = np.array([self.uv_of(i, j)[1] for i, j in zip(is_, js)])
        band = (vv > -0.08) & (vv < 0.09) & (np.abs(uu) > 0.012) & (np.abs(uu) < 0.11)
        eyes = {}
        for side, m in (("R", uu < 0), ("L", uu > 0)):      # image left (u<0) = character's right
            k = band & m
            if k.sum() < 3: raise RuntimeError(f"{self.tag}: no sclera found on side {side}")
            # keep the biggest blob around the median
            cu, cv = np.median(uu[k]), np.median(vv[k])
            for _ in range(4):                      # refine on the densest cluster
                kk = k & (np.abs(uu - cu) < 0.028) & (np.abs(vv - cv) < 0.014)
                if kk.sum() < 3: kk = k; break
                cu, cv = uu[kk].mean(), vv[kk].mean()
            eyes[side] = dict(u=float(uu[kk].mean()), v=float(vv[kk].mean()), w=float(np.ptp(uu[kk]) / 2 + 0.003), h=float(np.ptp(vv[kk]) / 2 + 0.002))
        iod = abs(eyes["L"]["u"] - eyes["R"]["u"]); ve = (eyes["L"]["v"] + eyes["R"]["v"]) / 2; uc = (eyes["L"]["u"] + eyes["R"]["u"]) / 2
        # centre column scan
        ic = int((uc + self.half) / (2 * self.half) * N)
        col = img[:, max(0, ic - 1):ic + 2].mean(1); lum = col @ np.array([0.2126, 0.7152, 0.0722])
        skin = np.median(lum[int(N * 0.45):int(N * 0.55)][lum[int(N * 0.45):int(N * 0.55)] > 0.25]) if (lum > 0.25).any() else 0.5
        dark = lum < 0.5 * skin
        j0 = int((self.half - (ve - 0.45 * iod)) / (2 * self.half) * N); j1 = int((self.half - (ve - 2.0 * iod)) / (2 * self.half) * N)
        runs = []; j = j0
        while j < min(j1, N):
            if dark[j]:
                k = j
                while k < N and dark[k]: k += 1
                runs.append((j, k)); j = k
            else: j += 1
        px = 2 * self.half / N; mouth_j = None; how = "ratio"
        if runs:
            a, b = runs[0]; mouth_j = b; how = "moustache"
        vm = (self.half - (mouth_j + 0.5) * px) if mouth_j is not None else ve - 1.2 * iod
        if mouth_j is not None:
            # The lips are geometry, not paint: the mouth line is the first groove under the moustache, where the
            # surface turns from facing down (underside of the upper lip) to facing up (top of the lower lip).
            # (A dark mark painted lower down, e.g. Jotha's lower-lip shadow, sits on the chin side and must not win.)
            g = self._lip_groove(uc, vm - 0.001, vm - 0.22 * iod)
            if g is not None: vm, how = g, "lip groove"
        vm += OVERRIDE.get(self.tag, {}).get("mouth_dv", 0.0)
        self.eyes, self.iod, self.ve, self.uc, self.vm, self.how = eyes, iod, ve, uc, vm, how
        return self

    def _lip_groove(self, uc, v_top, v_bot, step=0.0005):
        """First down->up normal flip of the surface between v_top and v_bot (centre +-3 columns), or None."""
        vs = np.arange(v_top, v_bot, -step); nu = []
        for v in vs:
            acc = []
            for du in (-0.006, -0.003, 0.0, 0.003, 0.006):
                p, n, _, _ = self.surf(uc + du, v)
                if p is not None: acc.append(n.dot(self.U))
            nu.append(np.mean(acc) if acc else 0.0)
        nu = np.array(nu); k = int(round(0.003 / step))
        for i in range(1, len(vs)):
            if nu[i - 1] < 0 <= nu[i] and nu[max(0, i - k):i].min() < -0.3 and nu[i:i + k].max() > 0.1:
                return float(vs[i - 1] + (vs[i] - vs[i - 1]) * (-nu[i - 1]) / (nu[i] - nu[i - 1]))
        return None

    def debug_npy(self, path):
        np.save(path, self.img)
        import json; json.dump(dict(eyes=self.eyes, uc=self.uc, vm=self.vm, ve=self.ve, iod=self.iod, half=self.half, how=self.how), open(path + ".json", "w"))

    def debug_png(self, path):
        from PIL import Image, ImageDraw
        im = Image.fromarray((np.clip(self.img, 0, 1) ** (1 / 1.0) * 255).astype(np.uint8)).resize((660, 660), Image.NEAREST); d = ImageDraw.Draw(im)
        sc = 660 / (2 * self.half)
        X = lambda u: (u + self.half) * sc; Y = lambda v: (self.half - v) * sc
        for e in self.eyes.values(): d.rectangle([X(e["u"] - e["w"]), Y(e["v"] + e["h"]), X(e["u"] + e["w"]), Y(e["v"] - e["h"])], outline=(0, 255, 0))
        d.line([X(self.uc - 0.03), Y(self.vm), X(self.uc + 0.03), Y(self.vm)], fill=(255, 0, 0), width=2)
        im.save(path)

# ------------------------------------------------------------------ rig building
def _driver(key_owner_id, data_path, root, prop):
    fc = key_owner_id.driver_add(data_path); d = fc.driver; d.type = 'SUM'
    v = d.variables.new(); v.name = "p"; v.type = 'SINGLE_PROP'
    v.targets[0].id_type = 'OBJECT'; v.targets[0].id = root; v.targets[0].data_path = f'["{prop}"]'

def _mat(name, col, rough=0.6):
    m = bpy.data.materials.get(name)
    if m: return m
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (*col, 1); b.inputs["Roughness"].default_value = rough
    return m

def _skinned_obj(name, Vw, faces, f, mats):
    """Mesh built in metric world-rest coords, stored in the body's local space, skinned 100% to the Head bone."""
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(f.Mi @ Vector(p)) for p in Vw], [], faces); me.update()
    for m in mats: me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    for c in f.body.users_collection: c.objects.link(o)
    o.parent = f.body.parent; o.matrix_parent_inverse = f.body.matrix_parent_inverse.copy(); o.matrix_basis = f.body.matrix_basis.copy()
    vg = o.vertex_groups.new(name="Head"); vg.add(list(range(len(Vw))), 1.0, 'REPLACE')
    md = o.modifiers.new("Armature", 'ARMATURE'); md.object = f.arm
    o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
    return o

def add(tag, root, arm, body, debug_dir=None):
    f = Face(tag, arm, body).detect()
    if debug_dir: f.debug_npy(f"{debug_dir}/face_{tag}.npy")
    F, U, R = f.F, f.U, f.R
    iod = f.iod; mw = 0.27 * iod                                   # mouth half-width
    pm, nm_, _, _ = f.surf(f.uc, f.vm)
    hinge = pm - F * 0.85 * iod + U * 0.1 * iod
    V = f.V; rel = V - np.array(pm)
    u = rel @ np.array(R); v = rel @ np.array(U); w = rel @ np.array(F)
    hw = f.hw
    # tight split at the lip groove: upper lip stays put, the whole lower lip drops with the jaw
    jaw = ss(0.0015, -0.004, v) * (1 - ss(0.75 * iod, 1.1 * iod, np.abs(u))) * ss(-0.9 * iod, -0.35 * iod, w) * ss(0.2, 0.7, hw)
    jaw *= 1 - ss(-0.9 * iod, -1.4 * iod, v) * ss(-0.2 * iod, -0.5 * iod, w)    # keep the throat in place
    def rot_about(points, wts, deg):
        Rm = Matrix.Rotation(math.radians(deg), 3, R)
        P = points - np.array(hinge); Q = P @ np.array(Rm).T
        return points + (Q - P) * wts[:, None]
    near = np.exp(-(v / (0.25 * iod)) ** 2) * ss(-0.5 * iod, -0.1 * iod, w) * ss(0.3, 0.7, hw)
    corner = near * np.exp(-((np.abs(u) - mw) / (0.45 * mw)) ** 2)
    inner = near * (1 - ss(0.0, mw * 1.2, np.abs(u)))
    brow_v0 = max(e["v"] + e["h"] for e in f.eyes.values()) - f.vm
    brow = np.zeros(len(V))
    for e in f.eyes.values():
        du = u - (e["u"] - f.uc); brow += np.exp(-(du / (0.6 * iod)) ** 2)
    brow = np.clip(brow, 0, 1) * np.exp(-((v - (brow_v0 + 0.02)) / 0.016) ** 2) * ss(-0.5 * iod, -0.15 * iod, w) * ss(0.3, 0.7, hw)
    sgn_u = np.sign(u)
    keys = {
        "Half": rot_about(V, jaw, -7),
        "Open": rot_about(V, jaw, -16),
        "O": rot_about(V, jaw, -8) + (-np.outer(sgn_u * corner * mw * 0.35, R) + np.outer(inner * 0.004, F)),
        "Wide": V + np.outer(sgn_u * corner * mw * 0.25, R),
        "Smile": V + np.outer(corner * 0.006, U) + np.outer(sgn_u * corner * 0.003, R),
        "BrowUp": V + np.outer(brow * 0.007, U),
        "BrowFrown": V + np.outer(-brow * 0.004, U) + np.outer(-sgn_u * brow * 0.002, R),
    }
    if body.data.shape_keys is None: body.shape_key_add(name="Basis")
    Mi = np.array(f.Mi)
    for name, P in keys.items():
        k = body.shape_key_add(name=name, from_mix=False)
        loc = (np.c_[P, np.ones(len(P))] @ Mi.T)[:, :3]
        k.data.foreach_set("co", loc.ravel())
        _driver(k, "value", root, KEYPROP[name])
    # ---- mouth cavity (dark, upper teeth), hidden behind the lips when closed
    NA, NB = 14, 7
    def cav_points(top, bot, width, inset):
        pts = []
        for jb in range(NB + 1):
            b = jb / NB
            for ia in range(NA + 1):
                a = -1 + 2 * ia / NA; prof = 1 - a * a
                vv = top * prof * (1 - b) - bot * prof * b
                p, n, _, _ = f.surf(f.uc + a * width, f.vm + vv)
                if p is None: p, n = pm, F
                pts.append(p + n * inset)
        return pts
    faces = [(jb * (NA + 1) + ia, jb * (NA + 1) + ia + 1, (jb + 1) * (NA + 1) + ia + 1, (jb + 1) * (NA + 1) + ia) for jb in range(NB) for ia in range(NA)]
    drop = lambda deg: (pm - hinge).length * math.sin(math.radians(deg))
    # closed = zero-height sliver already sitting in front of the lips (no area -> invisible, no slit), so a partly
    # open mouth grows from the lip line instead of a mouth that pokes through the skin on its way out
    base = cav_points(0.0, 0.0, mw * 0.8, 0.0015)
    cav = _skinned_obj(f"{tag}_MouthCav", base, faces, f, [_mat(f"{tag}_MouthCavM", (0.05, 0.008, 0.008), 0.8), _mat(f"{tag}_TeethM", (0.85, 0.82, 0.75), 0.4)])
    for i, p in enumerate(cav.data.polygons): p.material_index = 1 if i // NA == 0 else 0
    cav.shape_key_add(name="Basis")
    for name, (top, bot, wid, ins) in {"Half": (0.002, drop(7), 0.9, 0.0015), "Open": (0.003, drop(16), 1.0, 0.0015),
                                       "O": (0.003, drop(8), 0.55, 0.0055), "Wide": (0.001, 0.003, 1.25, 0.0015)}.items():
        k = cav.shape_key_add(name=name, from_mix=False)    # O sits further out: its lips push forward 4 mm
        loc = (np.c_[np.array(cav_points(top, bot, mw * wid, ins)), np.ones(len(base))] @ Mi.T)[:, :3]
        k.data.foreach_set("co", loc.ravel()); _driver(k, "value", root, KEYPROP[name])
    # ---- eyelids: skin-coloured patches, tucked inside the head when open, cover the painted eye on Blink
    skin = []
    for e in f.eyes.values():
        i = int((e["u"] + f.half) / (2 * f.half) * f.N); j = int((f.half - (e["v"] + e["h"] + 0.007)) / (2 * f.half) * f.N)
        skin.append(f.img[max(0, j - 1):j + 2, max(0, i - 2):i + 3].reshape(-1, 3).mean(0))
    sc = np.mean(skin, 0); lin = np.where(sc <= 0.04045, sc / 12.92, ((sc + 0.055) / 1.055) ** 2.4)
    lidm = _mat(f"{tag}_LidSkin", tuple(lin), 0.7); lash = _mat(f"{tag}_LidLash", (0.02, 0.015, 0.012), 0.7)
    for side, e in f.eyes.items():
        NA2, NB2 = 8, 4; ew, eh = e["w"] * 1.25, e["h"] * 1.6
        def lid_points(cover, inset):
            pts = []
            for jb in range(NB2 + 1):
                b = jb / NB2
                for ia in range(NA2 + 1):
                    a = -1 + 2 * ia / NA2
                    top = e["v"] + eh * (1 - 0.3 * a * a)
                    vv = top - b * cover * 2 * eh * (1 - 0.25 * a * a)
                    p, n, _, _ = f.surf(e["u"] + a * ew, vv)
                    if p is None: p, n = pm, F
                    pts.append(p + n * inset)
            return pts
        lf = [(jb * (NA2 + 1) + ia, jb * (NA2 + 1) + ia + 1, (jb + 1) * (NA2 + 1) + ia + 1, (jb + 1) * (NA2 + 1) + ia) for jb in range(NB2) for ia in range(NA2)]
        lid = _skinned_obj(f"{tag}_Lid{side}", lid_points(0.05, -0.003), lf, f, [lidm, lash])
        for i, p in enumerate(lid.data.polygons): p.material_index = 1 if i // NA2 == NB2 - 1 else 0
        lid.shape_key_add(name="Basis"); k = lid.shape_key_add(name="Blink", from_mix=False)
        loc = (np.c_[np.array(lid_points(1.0, 0.0018)), np.ones((NA2 + 1) * (NB2 + 1))] @ Mi.T)[:, :3]
        k.data.foreach_set("co", loc.ravel()); _driver(k, "value", root, "blink")
    root["face_detect"] = f"eyes {f.iod:.3f} m apart, mouth by {f.how}"
    return f

import unittest

import numpy as np
from PIL import Image

from avatarkit import checks, gaze
from avatarkit.config import Landmarks
from avatarkit.imaging import FaceGeometry
from avatarkit.sprites import pack

SKIN, WHITE, IRIS, PUPIL, INK = (245, 210, 190), (250, 250, 250), (60, 150, 110), (20, 40, 30), (20, 15, 15)


def face(iris_dx=0):
    """k = 1. Each eye: a white almond, a green iris (with a pupil) shifted by iris_dx,
    a dark upper lid line. Also the same face with empty (all white) eyes."""
    base = np.zeros((400, 400, 3), np.float32) + SKIN
    geo = FaceGeometry(Landmarks((140.0, 220.0), (255.0, 220.0), (197.0, 320.0)))
    yy, xx = np.mgrid[0:400, 0:400]
    for ex in (140, 255):
        e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / 12.0) ** 2
        base[e <= 1] = WHITE
        base[(e > 1) & (e <= 1.5) & (yy < 220)] = INK              # upper lid line
    empty = base.copy()
    for ex in (140, 255):
        e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / 12.0) ** 2
        r2 = (xx - ex - iris_dx) ** 2 + (yy - 222) ** 2
        base[(r2 <= 100) & (e <= 1)] = IRIS
        base[(r2 <= 16) & (e <= 1)] = PUPIL
    return base, empty, geo


class Irises(unittest.TestCase):
    def test_found_where_drawn(self):
        base, _, geo = face()
        found, note = gaze.irises(base, geo)
        self.assertEqual(len(found), 2, note)
        for e, ex in zip(found, (140, 255)):
            cx, cy, rx, ry = e["ellipse"]
            self.assertLess(abs(cx - ex), 2)
            self.assertTrue(9 <= rx <= 14, rx)                     # iris plus its outline
            layer = e["layer"]
            self.assertGreater(layer[222, ex, 3], 200)            # opaque in the middle
            self.assertEqual(layer[222, ex - 22, 3], 0)           # not the white beside it
            self.assertLess(np.abs(layer[222, ex + 7, :3] - IRIS).max(), 2)

    def test_top_is_drawn_in_without_the_lid_strokes(self):
        # a reddish lid stroke across the iris's top and the lid hiding the rest of it:
        # the layer still has the whole iris there, in its own colour
        base, _, geo = face()
        for ex in (140, 255):
            base[214:216, ex - 4:ex + 4] = (170, 70, 70)
        found, note = gaze.irises(base, geo)
        self.assertEqual(len(found), 2, note)
        for e, ex in zip(found, (140, 255)):
            cx, cy, rx, ry = e["ellipse"]
            layer = e["layer"]
            for y in (215, int(round(cy - ry + 3))):
                px = layer[y, int(round(cx))]
                self.assertGreater(px[3], 200, y)                  # opaque
                self.assertGreater(px[1], px[0] + 20, (y, px))     # green, not the lid's red
            self.assertEqual(layer[222, ex - 22, 3], 0)           # still not the white beside it

    def test_ellipse_follows_the_drawn_outline(self):
        # an outline drawn thicker on one side: the ellipse is the iris's edge against
        # the white, not the colour's extent plus a margin (which left a dark arc inside)
        base, _, geo = face()
        yy, xx = np.mgrid[0:400, 0:400]
        for ex in (140, 255):
            e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / 12.0) ** 2
            r2 = (xx - ex) ** 2 + (yy - 222) ** 2
            base[(r2 <= 144) & (e <= 1)] = IRIS
            base[(r2 > 64) & (r2 <= 144) & (xx > ex) & (e <= 1)] = INK
            base[(r2 <= 16) & (e <= 1)] = PUPIL
        found, note = gaze.irises(base, geo)
        self.assertEqual(len(found), 2, note)
        for e, ex in zip(found, (140, 255)):
            cx, cy, rx, ry = e["ellipse"]
            self.assertLess(abs(cx - ex), 0.8, cx)
            self.assertLess(abs(rx - 12), 1.2, rx)

    def test_no_lid_shadow_edge_across_the_iris(self):
        # the lid's shadow over the iris's top, ending in a hard arc: raised lids would
        # show that edge as a line, so the upper half has none
        base, _, geo = face()
        yy, xx = np.mgrid[0:400, 0:400]
        for ex in (140, 255):
            r2 = (xx - ex) ** 2 + (yy - 222) ** 2
            e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / 12.0) ** 2
            shadow = (r2 <= 100) & (e <= 1) & (yy < 216) & (r2 > 16)
            base[shadow] = (30, 80, 60)
        found, note = gaze.irises(base, geo)
        self.assertEqual(len(found), 2, note)
        for e, ex in zip(found, (140, 255)):
            col = e["layer"][212:221, ex + 5, :3].astype(float)
            steps = np.abs(np.diff(col, axis=0)).max()
            self.assertLess(steps, 25, col)

    def test_whites_reach_the_lid_line(self):
        # the pale, anti-aliased rows between the white and the lid's line join the mask
        # (faded there, the iris showed a pale line under the lid); the line doesn't
        _, empty, geo = face()
        wm = gaze.whites(empty, geo, [(140, 220), (255, 220)])
        img = empty.copy()
        top = int(np.nonzero(wm[:, 140])[0].min())
        img[top - 1, 130:150] = (200, 200, 200)                 # an anti-aliased row
        img[top - 2, 130:150] = INK
        wm2 = wm.copy()
        wm2[top, 130:150] = True
        out = gaze.up_to_the_lines(img, wm2, geo)
        self.assertTrue(out[top - 1, 140])
        self.assertFalse(out[top - 2, 140])

    def test_no_iris_no_gaze(self):
        _, empty, geo = face()
        found, note = gaze.irises(empty, geo)
        self.assertEqual(found, [])
        self.assertIn("iris", note)

    def test_whites_and_room(self):
        base, empty, geo = face()
        found, _ = gaze.irises(base, geo)
        wm = gaze.whites(empty, geo, [e["ellipse"][:2] for e in found])
        self.assertTrue(wm[222, 140] and wm[222, 255] and wm[222, 160])
        self.assertFalse(wm[222, 197])                            # skin between the eyes
        rng = gaze.room(wm, [e["ellipse"] for e in found])
        # 26 px half-width of the white, ~12 px of iris: room on both sides, alike
        self.assertTrue(4 <= rng["left"] <= 12 and 4 <= rng["right"] <= 12, rng)
        self.assertAlmostEqual(rng["left"], rng["right"], delta=1.5)
        self.assertGreater(rng["up"], rng["down"])

    def test_room_follows_the_roomier_eye(self):
        base, empty, geo = face(iris_dx=8)                        # irises pushed right
        found, _ = gaze.irises(base, geo)
        wm = gaze.whites(empty, geo, [e["ellipse"][:2] for e in found])
        rng = gaze.room(wm, [e["ellipse"] for e in found])
        self.assertGreater(rng["left"], rng["right"])

    def test_room_in_a_squint_whose_slit_sits_low(self):
        base, _, geo = face()
        found, _ = gaze.irises(base, geo)
        wm = np.zeros(base.shape[:2], bool)
        for ex in (140, 255):
            wm[230:234, ex - 24:ex + 24] = True                  # below the iris's middle rows
        rng = gaze.room(wm, [e["ellipse"] for e in found])
        self.assertGreater(rng["left"], 4)
        self.assertGreater(rng["right"], 4)

    def test_room_in_a_squint_whose_slit_grazes_the_middle(self):
        # a slit, low, whose narrow ends reach a row or two of the iris's middle: the
        # range still comes from the whole slit, not from those ends
        base, _, geo = face()
        found, _ = gaze.irises(base, geo)
        cx, cy, rx, ry = found[0]["ellipse"]
        wm = np.zeros(base.shape[:2], bool)
        top = int(cy + 0.5 * ry) - 2
        for ex in (140, 255):
            wm[top:top + 2, ex - 14:ex + 14] = True               # its narrow top
            wm[top + 2:top + 6, ex - 24:ex + 24] = True
        rng = gaze.room(wm, [e["ellipse"] for e in found])
        self.assertGreater(rng["left"], 4)
        self.assertGreater(rng["right"], 4)


def frame(ry):
    """Empty (all white) eyes opened to half-height ry (the base's: 12)."""
    img = np.zeros((400, 400, 3), np.float32) + SKIN
    yy, xx = np.mgrid[0:400, 0:400]
    for ex in (140, 255):
        e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / ry) ** 2
        img[e <= 1] = WHITE
        img[(e > 1) & (e <= 1.5) & (yy < 220)] = INK
    return img


class FrameMeasures(unittest.TestCase):
    def test_iris_left_and_opening(self):
        base, empty, geo = face()
        same = gaze.frame_measures(base, base, geo)
        self.assertGreater(same["iris_left"], 0.9)                # the base itself: irises there
        m = gaze.frame_measures(base, empty, geo)
        self.assertLess(m["iris_left"], 0.05)
        self.assertAlmostEqual(m["open_area"], 1.0, delta=0.1)
        self.assertGreater(gaze.frame_measures(base, frame(17), geo)["open_area"], 1.3)   # wide
        self.assertLess(gaze.frame_measures(base, frame(7), geo)["open_area"], 0.7)       # squint


class Rest(unittest.TestCase):
    def test_a_squint_lowers_the_irises_into_its_slit(self):
        ells = [(100.0, 100.0, 20.0, 30.0), (200.0, 100.0, 20.0, 30.0)]
        open_eye = np.zeros((300, 300), bool)
        open_eye[80:125, 60:240] = True          # the centre (row 100) inside the white
        self.assertEqual(gaze.rest(open_eye, ells), 0)
        slit = np.zeros((300, 300), bool)
        slit[110:121, 60:240] = True             # the upper lid below the centre
        self.assertEqual(gaze.rest(slit, ells), 15)   # to the slit's middle, row 115


class OwnBrows(unittest.TestCase):
    def test_wide_eye_keeps_its_lashes_but_not_its_brows(self):
        _, _, geo = face()
        img = frame(24)                                          # the white's top at 196
        for ex in (140, 255):
            img[183:196, ex - 20:ex + 20] = INK                  # lashes 13 k up, into the brow box
            img[158:164, ex - 35:ex + 35] = (70, 45, 45)         # the frame's own brows
        keep = gaze.without_own_brows(np.ones(img.shape[:2], np.float32), img, geo)
        self.assertGreater(keep[188, 140], 0.95)                 # lashes stay
        self.assertLess(keep[161, 140], 0.1)                     # brows go


class FrameChecks(unittest.TestCase):
    base_metrics = {"align_error": 50, "scale": 1.0, "scale_at_limit": False, "change_ratio": 0.4,
                    "mouth_offset_px": 0, "tone_shift": 1, "leak": 0, "eye_open_ratio": 1.0,
                    "locked_change": 0}

    def verdict(self, role, **m):
        return checks.evaluate(role, "eyes", {**self.base_metrics, **m})

    def test_iris_still_there_is_an_error(self):
        bad = self.verdict("eyes_empty", iris_left=0.9, open_area=1.0)
        self.assertFalse(bad["ok"])
        self.assertTrue(any(p["code"] == "content" for p in bad["problems"]))
        self.assertTrue(self.verdict("eyes_empty", iris_left=0.02, open_area=1.1)["ok"])

    def test_wide_must_be_wider_and_squint_narrower(self):
        self.assertTrue(self.verdict("eyes_wide", iris_left=0, open_area=1.5)["ok"])
        self.assertFalse(self.verdict("eyes_wide", iris_left=0, open_area=1.1)["ok"])
        self.assertTrue(self.verdict("eyes_squint", iris_left=0, open_area=0.6)["ok"])
        self.assertFalse(self.verdict("eyes_squint", iris_left=0, open_area=1.0)["ok"])
        self.assertFalse(self.verdict("eyes_squint", iris_left=0, open_area=0.0)["ok"])   # closed


class PackAlpha(unittest.TestCase):
    def test_rgba_layer_keeps_its_alpha(self):
        import tempfile, json
        from pathlib import Path
        base = Image.new("RGB", (64, 64), SKIN)
        iris = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        iris.paste(Image.new("RGBA", (10, 10), SKIN + (255,)), (20, 20))   # same colour as the base
        with tempfile.TemporaryDirectory() as d:
            m = pack("t", base, {"iris_l": iris}, out_root=Path(d))
            self.assertEqual(m["layers"]["iris_l"], {"file": "iris_l.png", "x": 20, "y": 20, "w": 10, "h": 10})


if __name__ == "__main__":
    unittest.main()


class LidFrames(unittest.TestCase):
    def test_closed_lids_cover_the_faint_crease_and_lower_lashes(self):
        # the transplant takes only strong changes: a faint crease above the open eye
        # and faint lower lashes stayed under closed lids (a doubled crease, a ghost)
        from types import SimpleNamespace
        from avatarkit import pipeline
        base, _, geo = face()
        yy, xx = np.mgrid[0:400, 0:400]
        faint = np.array(SKIN, np.float32) - 25
        for ex in (140, 255):
            base[(np.abs(yy - 195) <= 1) & (np.abs(xx - ex) < 22)] = faint     # crease
            base[(np.abs(yy - 236) <= 1) & (np.abs(xx - ex) < 15)] = faint     # lower lashes
        closed = np.zeros_like(base) + SKIN
        for ex in (140, 255):
            closed[(np.abs(yy - 222) <= 1) & (np.abs(xx - ex) < 26)] = INK     # the closed lid
        t = SimpleNamespace(image=Image.fromarray(base.astype(np.uint8)), aligned=Image.fromarray(closed.astype(np.uint8)))
        out = np.asarray(pipeline.lid_frame(base, t, geo), np.float32)
        for ex in (140, 255):
            self.assertLess(np.abs(out[195, ex] - SKIN).max(), 4)
            self.assertLess(np.abs(out[236, ex] - SKIN).max(), 4)
            self.assertLess(out[222, ex].max(), 60)

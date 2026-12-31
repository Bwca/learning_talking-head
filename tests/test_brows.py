import unittest

import numpy as np
from PIL import Image

from avatarkit.config import Landmarks
from avatarkit import brows as B
from avatarkit.checks import evaluate
from avatarkit.imaging import FaceGeometry, find_brows, fill_brows, transplant, Alignment

SKIN, BROW, HAIR = (250, 220, 200), (70, 45, 45), (190, 195, 205)


def face(hair_over_left=False):
    """A flat 'face': skin, two brown brows 50 px above the eyes, eyes 115 px apart."""
    img = np.zeros((400, 400, 3), np.float32) + SKIN
    geo = FaceGeometry(Landmarks((140.0, 220.0), (255.0, 220.0), (197.0, 320.0)))
    for ex in (140, 255):
        img[166:172, ex - 35:ex + 35] = BROW
    if hair_over_left:
        img[120:200, 100:110] = HAIR           # a strand from above, crossing the left brow
        img[120:200, 99] = img[120:200, 110] = (20, 20, 20)   # with dark outlines
        img[120:150, 60:160] = HAIR            # the fringe it hangs from
    return img, geo


class Brows(unittest.TestCase):
    def test_finds_both_brows(self):
        img, geo = face()
        m = find_brows(img, geo)
        self.assertGreater(m[166:172, 105:175].mean(), 0.9)
        self.assertGreater(m[166:172, 220:290].mean(), 0.9)
        self.assertFalse(m[:160].any() or m[180:].any())

    def test_low_brows_are_found_but_not_lashes(self):
        img, geo = face()
        img[166:172] = SKIN
        for ex in (140, 255):
            img[180:199, ex - 35:ex + 35] = BROW      # 40-21 k above the eye: past the box bottom
            img[199:203, ex - 35:ex + 35] = (225, 170, 150)   # lighter lid shading under it
        m = find_brows(img, geo)
        self.assertGreater(m[180:199, 110:170].mean(), 0.9)
        self.assertFalse(m[199:].any())                # the shading stays
        img2, _ = face()
        img2[192:198, 110:170] = BROW                  # lashes: only 4 k up into the box
        img2[166:172] = SKIN
        self.assertFalse(find_brows(img2, geo)[192:198].any())

    def test_brow_under_hair_is_found_by_mirroring(self):
        img, geo = face(hair_over_left=True)
        m = find_brows(img, geo)
        self.assertGreater(m[166:172, 115:175].mean(), 0.8)
        self.assertFalse(m[120:150].any())        # not the fringe

    def test_fill_paints_skin_where_the_brows_were(self):
        img, geo = face()
        out, area = fill_brows(img, geo)
        self.assertLess(np.abs(out[166:172, 110:170] - SKIN).max(), 12)
        self.assertGreater(area[168, 140], 0.9)
        self.assertEqual(area[100, 140], 0)

    def test_expression_leaves_no_trace_of_the_base_brows(self):
        # an expression with the brows moved up and out: the base's brows, outer
        # ends past the region ellipses included, must be gone from the upper layer
        img, geo = face()
        for ex in (140, 255):
            img[168:176, ex - 50:ex - 35] = BROW if ex == 140 else SKIN   # a long outer tip
            img[168:176, ex + 35:ex + 50] = BROW if ex == 255 else SKIN
        var = np.zeros_like(img) + SKIN
        for ex in (140, 255):
            var[150:156, ex - 35:ex + 35] = BROW
        t = transplant(Image.fromarray(img.astype(np.uint8)), Image.fromarray(var.astype(np.uint8)), geo,
                       "upper", alignment=Alignment(1.0, 0.0, 0.0, 0.0))
        out = np.asarray(t.image, np.float32)
        self.assertLess(np.abs(out[166:176] - SKIN).max(), 12)
        self.assertLess(np.abs(out[150:156, 110:170] - BROW).max(), 12)


class MovingBrows(unittest.TestCase):
    def test_bare_face_and_two_brows_with_their_ends(self):
        img, geo = face()
        bare, _, note = B.bare(img, geo)
        self.assertIn("filled", note)
        self.assertLess(np.abs(bare[166:172, 110:170] - SKIN).max(), 12)
        sides = B.layers(img, bare, geo, B.hair(img, geo))
        self.assertEqual([s["side"] for s in sides], ["l", "r"])
        left, right = sides
        # the inner ends face the nose
        self.assertGreater(left["inner"][0], left["outer"][0])
        self.assertLess(right["inner"][0], right["outer"][0])
        self.assertAlmostEqual(left["outer"][0], 105, delta=3)
        self.assertGreater(left["layer"][169, 140, 3], 200)       # opaque on the brow
        self.assertEqual(left["layer"][169, 255, 3], 0)           # only its own side

    def test_no_brows_image_gives_the_bare_face(self):
        img, geo = face()
        nb = np.zeros_like(img) + SKIN
        nb[300:310] = (0, 0, 0)                                  # away from the brows: not taken
        bare, _, note = B.bare(img, geo, nb)
        self.assertIn("no_brows", note)
        self.assertLess(np.abs(bare[166:172, 110:170] - SKIN).max(), 3)
        self.assertEqual(np.abs(bare[300:310] - img[300:310]).max(), 0)

    def test_thin_tip_past_the_end_is_part_of_the_brow(self):
        img, geo = face()
        img[172:182, 98:105] = BROW            # drawn low at the outer end, below the finder's box
        m = B.brow_mask(img, geo)
        self.assertTrue(m[178, 100])
        self.assertFalse(m[200:].any())

    def test_hair_from_the_fringe_is_kept_in_front(self):
        img, geo = face(hair_over_left=True)
        hm = B.hair(img, geo)
        self.assertTrue(hm[160:188, 101:109].all())             # the strand over the brow (down to the lashes)
        self.assertFalse(hm[166:172, 220:290].any())            # not the other brow
        bare, _, _ = B.bare(img, geo)
        self.assertLess(np.abs(bare[160:188, 101:109] - HAIR).max(), 12)   # the strand stays

    def test_brow_is_drawn_over_the_hair_crossing_it(self):
        img, geo = face()
        img[120:150, 60:200] = HAIR                              # a fringe
        img[120:190, 132:142] = HAIR                             # a strand from it, across the left brow
        img[120:190, 131] = img[120:190, 142] = (20, 20, 20)     # with dark outlines
        bare, _, _ = B.bare(img, geo)
        left = B.layers(img, bare, geo, B.hair(img, geo))[0]
        a, rgb = left["layer"][..., 3], left["layer"][..., :3]
        # under the strand the brow goes on: opaque, in the brow's colour
        self.assertGreater(a[169, 137], 200)
        self.assertLess(np.abs(rgb[169, 137] - BROW).max(), 25)
        self.assertLess(a[180, 137], 10)                         # not the strand below it
        self.assertLess(a[155, 137], 10)                         # nor above

    def test_no_brows_check_rejects_an_image_with_brows(self):
        metrics = {"align_error": 10, "scale": 1, "scale_at_limit": False, "change_ratio": 0.3,
                   "mouth_offset_px": 0, "tone_shift": 0, "leak": 0, "brows_left": 0.9}
        v = evaluate("no_brows", "brows", metrics)
        self.assertFalse(v["ok"])
        self.assertIn("content", [p["code"] for p in v["problems"]])
        metrics["brows_left"] = 0.05
        self.assertTrue(evaluate("no_brows", "brows", metrics)["ok"])


if __name__ == "__main__":
    unittest.main()

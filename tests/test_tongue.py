import unittest

import numpy as np

from avatarkit.config import Landmarks
from avatarkit.imaging import FaceGeometry, hide_teeth, mouth_opening, raise_tongue

SKIN, CAVITY, TONGUE, TEETH, LIP = (245, 215, 195), (80, 30, 40), (205, 110, 120), (250, 250, 250), (200, 140, 140)


def open_mouth(tongue=True, skin=SKIN, lip_line=True):
    """Eyes 115 px apart (k = 1); an open mouth: teeth on top, cavity, tongue at the bottom,
    red lips round it, and (as drawn in anime styles) a dark inner line along the lower lip."""
    img = np.zeros((400, 400, 3), np.float32) + skin
    geo = FaceGeometry(Landmarks((140.0, 200.0), (255.0, 200.0), (197.0, 300.0)))
    yy, xx = np.mgrid[0:400, 0:400]
    e = ((xx - 197) / 24.0) ** 2 + ((yy - 306) / 12.0) ** 2
    img[e <= 1.25] = LIP
    img[e <= 1] = CAVITY
    img[(e <= 1) & (yy < 297)] = TEETH
    if tongue:
        img[(e <= 1) & (yy > 311)] = TONGUE
    if lip_line:
        img[(e <= 1) & (e > 0.8) & (yy > 306)] = CAVITY
    return img, geo


class Tongue(unittest.TestCase):
    def test_finds_the_opening_not_teeth_or_lips(self):
        img, geo = open_mouth()
        op, t = mouth_opening(img, geo)
        self.assertTrue(op[306, 197] and op[314, 197])
        self.assertFalse(op[294, 197])            # teeth
        self.assertFalse(op[306, 197 + 26])       # lip
        self.assertTrue(t[314, 197] and not t[303, 197])
        self.assertFalse(t[319, 197])             # lower lip

    def test_red_lips_without_a_line_are_left_alone(self):
        img, geo = open_mouth(lip_line=False)
        op, t = mouth_opening(img, geo)
        self.assertFalse(op[319, 197] or t[319, 197])
        out, _ = raise_tongue(img, geo)
        self.assertLess(np.abs(out[319, 197] - LIP).max(), 3)

    def test_tip_is_raised_in_the_tongue_colour_and_stays_inside(self):
        img, geo = open_mouth()
        out, note = raise_tongue(img, geo)
        self.assertIn("from the mouth itself", note)
        mid = out[302, 197]                         # cavity above the tongue, at the centre
        self.assertLess(np.abs(mid - TONGUE).max(), 30)
        self.assertLess(np.abs(out[302, 180] - CAVITY).max(), 5)   # the sides stay dark
        changed = np.abs(out - img).max(axis=2) > 2
        self.assertFalse(changed[:296].any())       # teeth untouched
        self.assertFalse((changed & ~(((np.mgrid[0:400, 0:400][1] - 197) / 24.0) ** 2 +
                                       ((np.mgrid[0:400, 0:400][0] - 306) / 12.0) ** 2 <= 1.1)).any())

    def test_without_a_visible_tongue_a_default_colour(self):
        img, geo = open_mouth(tongue=False)
        out, note = raise_tongue(img, geo)
        self.assertIn("default", note)
        self.assertGreater(out[304, 197, 0] - out[304, 197, 1], 50)

    def test_dark_skin_and_closed_mouth(self):
        img, geo = open_mouth(skin=(120, 80, 60))
        self.assertTrue(mouth_opening(img, geo)[0].any())
        closed = np.zeros((400, 400, 3), np.float32) + SKIN
        closed[305:307, 175:220] = (90, 50, 50)     # just a lip line
        out, note = raise_tongue(closed, open_mouth()[1])
        self.assertIsNone(out)


class HideTeeth(unittest.TestCase):
    def pucker(self):
        """k = 1: a small round opening, dark outline round a white tooth; a white shine on the lip."""
        img = np.zeros((400, 400, 3), np.float32) + SKIN
        geo = FaceGeometry(Landmarks((140.0, 200.0), (255.0, 200.0), (197.0, 300.0)))
        yy, xx = np.mgrid[0:400, 0:400]
        r = np.hypot(xx - 197, yy - 302)
        img[r <= 9] = (10, 5, 5)
        img[r <= 6] = TEETH
        img[(np.abs(xx - 185) <= 2) & (np.abs(yy - 316) <= 2)] = TEETH     # shine on the lower lip
        return img, geo, r

    def test_enclosed_tooth_goes_dark_shine_stays(self):
        img, geo, r = self.pucker()
        out, share = hide_teeth(img, geo)
        self.assertGreater(share, 0)
        self.assertLess(out[302, 197].mean(), 90)                   # the opening is dark now
        self.assertGreater(out[302, 197, 0], out[302, 197, 1])      # and reddish, not grey
        self.assertLess(np.abs(out[316, 185] - TEETH).max(), 2)     # the shine is untouched
        self.assertLess(np.abs(out[r > 10] - img[r > 10]).max(), 1) # nothing outside the outline

    def test_no_enclosed_teeth_nothing_to_do(self):
        img, geo, r = self.pucker()
        img[r <= 6] = (10, 5, 5)
        self.assertIsNone(hide_teeth(img, geo)[0])


if __name__ == "__main__":
    unittest.main()

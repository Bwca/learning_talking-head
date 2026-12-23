import unittest

import numpy as np

from avatarkit.config import Landmarks
from avatarkit.imaging import FaceGeometry, find_brows, lift_brows, brow_height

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

    def test_brow_under_hair_is_found_by_mirroring(self):
        img, geo = face(hair_over_left=True)
        m = find_brows(img, geo)
        self.assertGreater(m[166:172, 115:175].mean(), 0.8)
        self.assertFalse(m[120:150].any())        # not the fringe

    def test_lift_moves_the_brows_and_fills_skin(self):
        img, geo = face()
        up = lift_brows(img, geo, 7)
        self.assertAlmostEqual(brow_height(img, geo) - brow_height(up, geo), 7, delta=1)
        # where the brows were is skin again
        self.assertLess(np.abs(up[170:172, 120:160] - SKIN).max(), 12)


if __name__ == "__main__":
    unittest.main()

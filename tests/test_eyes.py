import unittest

import numpy as np

from avatarkit.config import Landmarks
from avatarkit.imaging import FaceGeometry, half_close_eyes

SKIN, LID, WHITE, IRIS, INK, BROW = (245, 210, 190), (235, 200, 180), (250, 250, 250), (110, 70, 50), (20, 15, 15), (70, 45, 45)


def eyes():
    """k = 1. Each eye: a white almond with an iris, a thick dark upper lid line, brows above."""
    base = np.zeros((400, 400, 3), np.float32) + SKIN
    closed = base.copy()
    geo = FaceGeometry(Landmarks((140.0, 220.0), (255.0, 220.0), (197.0, 320.0)))
    yy, xx = np.mgrid[0:400, 0:400]
    for ex in (140, 255):
        e = ((xx - ex) / 26.0) ** 2 + ((yy - 220) / 10.0) ** 2
        base[e <= 1] = WHITE
        base[((xx - ex) ** 2 + (yy - 220) ** 2 <= 81) & (e <= 1)] = IRIS
        base[(e <= 1.45) & (e > 1) & (yy < 220)] = INK            # upper lid line
        base[166:172, ex - 35:ex + 35] = closed[166:172, ex - 35:ex + 35] = BROW
        closed[e <= 1.45] = LID
        closed[(np.abs(yy - 226) <= 1) & (np.abs(xx - ex) <= 26)] = INK   # closed lashes
    return base, closed, geo


class HalfEyes(unittest.TestCase):
    def test_lid_comes_down_to_the_middle(self):
        base, closed, geo = eyes()
        out, note = half_close_eyes(base, closed, geo)
        self.assertIn("50%", note)
        col = out[200:235, 140]
        dark = np.nonzero(col.mean(axis=1) < 60)[0] + 200
        self.assertTrue(((dark >= 214) & (dark <= 222)).any(), dark)   # lid line near the middle
        self.assertLess(np.abs(out[209, 140] - LID).max(), 25)           # lid skin above it
        self.assertLess(np.abs(out[226, 128] - WHITE).max(), 10)         # lower half still open
        self.assertFalse(np.abs(out[160:175] - base[160:175]).max() > 1) # brows untouched

    def test_no_lid_line_no_frame(self):
        base, closed, geo = eyes()
        flat = np.zeros_like(base) + SKIN
        out, note = half_close_eyes(flat, closed, geo)
        self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()

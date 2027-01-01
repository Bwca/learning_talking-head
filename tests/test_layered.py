import unittest

import numpy as np

from avatarkit import layered
from avatarkit.config import Landmarks

MAGENTA = (255, 0, 255)
CREAM = (253, 251, 244)
SKIN = (250, 220, 200)


def canvas(colour, size=200):
    return np.zeros((size, size, 3), np.float32) + colour


class KeyOut(unittest.TestCase):
    def test_part_comes_off_its_background_without_a_fringe(self):
        img = canvas(MAGENTA)
        yy, xx = np.mgrid[0:200, 0:200]
        r = np.hypot(xx - 100, yy - 100)
        a = np.clip(30.5 - r, 0, 1)[..., None]                      # a soft-edged disc
        img = img * (1 - a) + np.array([240.0, 225, 200]) * a        # blond on magenta
        rgb, alpha = layered.key_out(img)
        self.assertGreater(alpha[100, 100], 0.99)
        self.assertEqual(alpha[5, 5], 0)
        # the soft edge: unmixed back to the part's colour, not purple
        edge = (alpha > 0.1) & (alpha < 0.9)
        self.assertTrue(edge.any())
        px = rgb[edge]
        purple = (px[:, 0] + px[:, 2]) / 2 - px[:, 1]               # magenta-ness
        self.assertLess(purple.max(), (240 + 200) / 2 - 225 + 10)
        self.assertLess(np.abs(px - [240, 225, 200]).max(), 40)

    def test_specks_are_dropped(self):
        img = canvas(MAGENTA)
        img[50, 50] = (30, 30, 30)                                   # a JPEG speck
        img[100:140, 100:140] = (30, 30, 30)
        _, alpha = layered.key_out(img)
        self.assertEqual(alpha[50, 50], 0)
        self.assertEqual(alpha[120, 120], 1)


class Fitting(unittest.TestCase):
    def test_place_scales_a_box_into_another(self):
        rgb = canvas((0, 0, 0))
        a = np.zeros((200, 200), np.float32)
        a[20:60, 20:100] = 1                                         # 80 x 40
        _, out = layered.place(rgb, a, (20, 20, 100, 60), (110, 150, 150, 170), a.shape)
        ys, xs = np.nonzero(out > 0.5)
        self.assertLessEqual(abs(xs.min() - 110), 1)
        self.assertLessEqual(abs(xs.max() - 149), 1)
        self.assertLessEqual(abs(ys.min() - 150), 1)
        self.assertLessEqual(abs(ys.max() - 169), 1)

    def test_fit_to_finds_scale_and_shift(self):
        a = np.zeros((256, 256), np.float32)
        a[40:120, 60:140] = 1
        target = np.zeros((256, 256), bool)
        target[90:186, 100:196] = True                               # 1.2 times, moved
        s, tx, ty = layered.fit_to(a, target, ~target)
        self.assertAlmostEqual(s, 1.2, delta=0.05)
        moved = layered.similarity(a, s, tx, ty, a.shape) > 0.5
        overlap = (moved & target).sum() / target.sum()
        self.assertGreater(overlap, 0.85)


class Landmarks_(unittest.TestCase):
    def face(self):
        img = canvas(CREAM, 400)
        yy, xx = np.mgrid[0:400, 0:400]
        img[((xx - 200) / 120) ** 2 + ((yy - 200) / 160) ** 2 <= 1] = SKIN      # the head
        for ex in (150, 250):
            img[((xx - ex) / 25) ** 2 + ((yy - 180) / 14) ** 2 <= 1] = (255, 255, 255)
        mouth_open = img.copy()
        mouth_open[((xx - 200) / 18) ** 2 + ((yy - 270) / 12) ** 2 <= 1] = (90, 30, 30)
        return img, mouth_open

    def test_eyes_and_mouth_found_on_the_parts(self):
        face, mouth_open = self.face()
        lm = layered.landmarks(face, mouth_open)
        self.assertIsNotNone(lm)
        self.assertLess(abs(lm.eye_left[0] - 150), 1.5)
        self.assertLess(abs(lm.eye_right[0] - 250), 1.5)
        self.assertLess(abs(lm.eye_left[1] - 180), 1.5)
        self.assertLess(abs(lm.mouth[0] - 200), 1.5)
        self.assertLess(abs(lm.mouth[1] - 270), 1.5)

    def test_cheeks_where_the_blueprint_is_pinker(self):
        face, _ = self.face()
        yy, xx = np.mgrid[0:400, 0:400]
        lm = Landmarks((150.0, 180.0), (250.0, 180.0), (200.0, 270.0))
        for cx in (140, 260):
            face[((xx - cx) / 20) ** 2 + ((yy - 225) / 12) ** 2 <= 1] = (250, 195, 190)
        boxes = layered.cheeks(face, lm)
        self.assertEqual(len(boxes), 2)
        for (x0, y0, x1, y1), cx in zip(boxes, (140, 260)):
            self.assertLess(abs((x0 + x1) / 2 - cx), 2)
            self.assertLess(abs((y0 + y1) / 2 - 225), 2)

    def test_ears_beside_the_eyes_behind_their_line(self):
        face, _ = self.face()
        yy, xx = np.mgrid[0:400, 0:400]
        lm = Landmarks((150.0, 180.0), (250.0, 180.0), (200.0, 270.0))
        head = np.sqrt(((xx - 200) / 120) ** 2 + ((yy - 200) / 160) ** 2)
        for cx in (72, 328):
            ear = ((xx - cx) / 16) ** 2 + ((yy - 200) / 26) ** 2 <= 1
            face[ear & (head > 1)] = SKIN
            face[ear & (np.abs(head - 1) < 0.025)] = (40, 30, 30)      # the line closing it off
        m = layered.ears(face, lm)
        for cx, side in ((72, xx < 200), (328, xx >= 200)):
            ys, xs = np.nonzero(m & side)
            self.assertGreater(len(xs), 100)
            self.assertLess(abs(xs.mean() - cx), 6)
            self.assertLess(abs(ys.mean() - 200), 6)
        self.assertFalse(m[180, 150] or m[270, 200])                    # not the face

    def test_front_hair_off_the_face_below_the_eyes(self):
        face, _ = self.face()
        lm = Landmarks((150.0, 180.0), (250.0, 180.0), (200.0, 270.0))
        a = np.ones((400, 400), np.float32)
        out = layered.show_face(a, face, lm, [])
        self.assertLess(out[250, 200], 0.05)        # the cheek, under the eyes
        self.assertGreater(out[120, 200], 0.95)     # the forehead: bangs stay
        self.assertGreater(out[250, 30], 0.95)      # beside the head

    def test_irises_on_a_magenta_background(self):
        face, _ = self.face()
        face[np.all(face == CREAM, axis=2)] = (255, 0, 200)
        yy, xx = np.mgrid[0:400, 0:400]
        for ex in (150, 250):
            face[((xx - ex) / 10) ** 2 + ((yy - 180) / 10) ** 2 <= 1] = (140, 70, 30)
        band = np.ones((400, 400), bool)
        c = layered.iris_centres(face, band)
        self.assertEqual(len(c), 2)
        self.assertLess(abs(c[0][0] - 150), 1.5)
        self.assertLess(abs(c[1][0] - 250), 1.5)

    def test_no_ears_no_mask(self):
        face, _ = self.face()
        lm = Landmarks((150.0, 180.0), (250.0, 180.0), (200.0, 270.0))
        self.assertEqual(layered.ears(face, lm).sum(), 0)


if __name__ == "__main__":
    unittest.main()

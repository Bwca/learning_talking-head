import unittest

import numpy as np

from avatarkit import imaging
from avatarkit.config import Landmarks
from avatarkit.imaging import FaceGeometry

SKIN, INK = (240, 200, 180), (90, 50, 40)


def face(nose_y, mouth_y):
    """Skin, two eyes, a nose and a mouth (dark marks) on a 400 x 400 image."""
    img = np.full((400, 400, 3), SKIN, np.float32)
    for x in (140, 255):
        img[150:162, x - 15:x + 15] = INK
    img[nose_y - 4:nose_y + 4, 192:208] = INK
    img[mouth_y - 3:mouth_y + 3, 175:225] = INK
    return img


class NoseOffset(unittest.TestCase):
    def setUp(self):
        self.geo = FaceGeometry(Landmarks(eye_left=(140, 156), eye_right=(255, 156), mouth=(200, 260)))

    def test_same_face_no_offset(self):
        self.assertEqual(imaging.nose_offset(face(215, 260), face(215, 260), self.geo), 0)

    def test_a_shorter_middle_of_the_face_is_measured(self):
        # the generator drew the nose 12 px higher (the eyes and jaw still line up)
        self.assertEqual(imaging.nose_offset(face(215, 260), face(203, 248), self.geo), -12)


if __name__ == "__main__":
    unittest.main()

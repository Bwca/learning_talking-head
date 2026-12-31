import unittest

from avatarkit import checks


def mouth(open_, width=0.6, teeth=0.0, base=0.08):
    return {"mouth_open": open_, "mouth_open_base": base, "mouth_w_ratio": width, "teeth": teeth}


# a well-made set: D biggest, F narrowest, B/F/G small, G no more open than B, E no more
# open than C
GOOD = {
    "mouth_B": mouth(0.20, 0.93, 0.11),
    "mouth_C": mouth(0.29, 0.61),
    "mouth_D": mouth(0.45, 0.55),
    "mouth_E": mouth(0.28, 0.52),
    "mouth_F": mouth(0.14, 0.34),
    "mouth_G": mouth(0.09, 0.67, 0.02),
    "mouth_H": mouth(0.29, 0.61),
}


class Relations(unittest.TestCase):
    def test_good_set_has_no_warnings(self):
        self.assertEqual({r: p for r, p in checks.relations(GOOD).items() if p}, {})

    def test_same_set_on_another_scale_too(self):
        # thick dark lips: everything, the closed mouth included, measures 0.15 more
        shifted = {r: {**m, "mouth_open": m["mouth_open"] + 0.15, "mouth_open_base": 0.23} for r, m in GOOD.items()}
        self.assertEqual({r: p for r, p in checks.relations(shifted).items() if p}, {})

    def test_swapped_d_and_e_warn_on_both(self):
        swapped = {**GOOD, "mouth_D": GOOD["mouth_E"], "mouth_E": GOOD["mouth_D"]}
        rel = checks.relations(swapped)
        self.assertTrue(any("biggest" in p["message"] for p in rel["mouth_D"]))
        self.assertTrue(any("biggest" in p["message"] for p in rel["mouth_E"]))

    def test_e_more_open_than_c_warns_but_isnt_a_swap_sign(self):
        rel = checks.relations({**GOOD, "mouth_E": mouth(0.39, 0.52)})
        e = [p for p in rel["mouth_E"] if p["code"] == "proportion"]
        self.assertTrue(e and "more open than mouth_C" in e[0]["message"])
        from avatarkit.pipeline import _warning_count
        self.assertEqual(_warning_count(rel), 0)

    def test_wide_f_warns(self):
        rel = checks.relations({**GOOD, "mouth_F": mouth(0.14, 0.9)})
        self.assertTrue(any("narrowest" in p["message"] for p in rel["mouth_F"]))

    def test_partial_sets_compare_what_is_there(self):
        self.assertEqual(checks.relations({"mouth_F": GOOD["mouth_F"]}), {"mouth_F": []})


class PerImage(unittest.TestCase):
    def metrics(self, **m):
        base = {"scale_at_limit": False, "align_error": 300, "change_ratio": 0.3, "mouth_offset_px": 0,
                "tone_shift": 2, "leak": 0.1}
        return {**base, **m}

    def test_closed_d_is_an_error(self):
        v = checks.evaluate("mouth_D", "mouth", self.metrics(**mouth(0.12)))
        self.assertFalse(v["ok"])

    def test_teeth_count_for_a_nearly_closed_g(self):
        v = checks.evaluate("mouth_G", "mouth", self.metrics(**mouth(0.09, 0.67, 0.02)))
        self.assertTrue(v["ok"], v)

    def test_a_narrow_pucker_is_not_closed(self):
        # a long closed line covers as much of the mouth region as a small round opening:
        # an F much narrower than the closed mouth is a pucker; one as wide is closed
        self.assertTrue(checks.evaluate("mouth_F", "mouth", self.metrics(**mouth(0.092, 0.37, base=0.097)))["ok"])
        self.assertFalse(checks.evaluate("mouth_F", "mouth", self.metrics(**mouth(0.092, 0.9, base=0.097)))["ok"])

    def test_openness_is_relative_to_the_base(self):
        # 0.30 is wide open for a base of 0.08 but only slightly open for 0.23
        self.assertFalse(checks.evaluate("mouth_F", "mouth", self.metrics(**mouth(0.40, 0.3)))["ok"])
        self.assertTrue(checks.evaluate("mouth_F", "mouth", self.metrics(**mouth(0.40, 0.3, base=0.23)))["ok"])


class FTeeth(unittest.TestCase):
    def test_teeth_in_an_oo_mouth_warn(self):
        base = PerImage().metrics(**mouth(0.14, 0.34))
        self.assertFalse(any(p["code"] == "teeth" for p in checks.evaluate("mouth_F", "mouth", {**base, "teeth_share": 0.05})["problems"]))
        v = checks.evaluate("mouth_F", "mouth", {**base, "teeth_share": 0.16})
        self.assertTrue(v["ok"] and any(p["code"] == "teeth" for p in v["problems"]))
        # other mouths may show teeth
        self.assertFalse(any(p["code"] == "teeth" for p in checks.evaluate("mouth_D", "mouth", {**PerImage().metrics(**mouth(0.45)), "teeth_share": 0.3})["problems"]))


if __name__ == "__main__":
    unittest.main()

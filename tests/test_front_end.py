import math
import shutil
import unittest

from verify import (GAIN, MAX_COMPLEX_ERROR, MAX_DC_ERROR_V, MAX_PASSBAND_LOSS_DB,
                    MIN_NYQUIST_ATTENUATION_DB, NOMINAL, attenuation_db,
                    corners, response, verify)


class AnalyticTests(unittest.TestCase):
    def test_dc_and_pole_reference(self):
        self.assertEqual(response(0), complex(GAIN))
        # Each isolated RC pole is down 3.0103 dB at its own cutoff.
        first_cutoff = 1 / (2 * math.pi * (NOMINAL.rs + NOMINAL.r1) * NOMINAL.c1)
        second_cutoff = 1 / (2 * math.pi * NOMINAL.r2 * NOMINAL.c2)
        expected_loss = 10 * math.log10(2 * (1 + (first_cutoff / second_cutoff) ** 2))
        self.assertAlmostEqual(attenuation_db(response(first_cutoff)), expected_loss)
        self.assertAlmostEqual(attenuation_db(response(100)), 0.5192584958, places=8)
        self.assertAlmostEqual(attenuation_db(response(2000)), 28.176612424, places=8)

    def test_unique_corner_bounds_and_monotonicity(self):
        parts = list(corners())
        self.assertEqual(len(parts), 32)
        self.assertEqual(len({components for _, components in parts}), 32)
        frequencies = (0, 100, 1000, 2000, 20000)
        for _, components in parts:
            losses = [attenuation_db(response(f, components)) for f in frequencies]
            self.assertEqual(losses, sorted(losses))
        worst_passband = max(parts, key=lambda corner: attenuation_db(response(100, corner[1])))
        worst_stopband = min(parts, key=lambda corner: attenuation_db(response(2000, corner[1])))
        self.assertEqual(worst_passband[0], "HHHHH")
        self.assertEqual(worst_stopband[0], "LLLLL")


class SpiceTests(unittest.TestCase):
    def test_full_tolerance_verification(self):
        self.assertTrue(shutil.which("ngspice"), "Install ngspice before running the verification suite.")
        summary, cases, sweep = verify()
        self.assertEqual(summary["cases"], 33)
        self.assertEqual(summary["tolerance_corners"], 32)
        self.assertEqual(len(sweep), 2000)
        self.assertEqual(max(cases, key=lambda case: case["passband_loss_db"])["case"], "HHHHH")
        self.assertEqual(min(cases, key=lambda case: case["nyquist_attenuation_db"])["case"], "LLLLL")
        self.assertLessEqual(summary["worst_passband_loss_db"], MAX_PASSBAND_LOSS_DB)
        self.assertGreaterEqual(summary["worst_nyquist_attenuation_db"], MIN_NYQUIST_ATTENUATION_DB)
        self.assertLessEqual(summary["maximum_complex_gain_error"], MAX_COMPLEX_ERROR)
        self.assertLessEqual(summary["maximum_dc_error_v"], MAX_DC_ERROR_V)
        self.assertTrue(summary["all_pass"])


if __name__ == "__main__":
    unittest.main()

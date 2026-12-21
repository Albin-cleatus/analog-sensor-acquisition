import math
import shutil
import unittest

from verify import (ADC_LSB_V, GAIN, MAX_ALIAS_LSB, MAX_COMPLEX_ERROR, MAX_DC_ERROR_V,
                    MAX_PASSBAND_LOSS_DB, MIN_NYQUIST_ATTENUATION_DB, NOMINAL,
                    acquisition_response, attenuation_db, corners, response, verify,
                    verify_acquisition, verify_acquisition_corners)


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

    def test_acquisition_analytical_time_constant(self):
        self.assertEqual(acquisition_response(0), 0)
        self.assertAlmostEqual(acquisition_response(20e-9), 2.4 * (1 - math.exp(-1)))
        residual = (2.4 - acquisition_response(200e-9)) / ADC_LSB_V
        self.assertAlmostEqual(residual, 0.1352422635, places=8)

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
        self.assertLessEqual(summary["worst_alias_peak_lsb"], MAX_ALIAS_LSB)
        self.assertAlmostEqual(summary["worst_alias_peak_lsb"], 2.97438693, places=6)
        self.assertLessEqual(summary["maximum_complex_gain_error"], MAX_COMPLEX_ERROR)
        self.assertLessEqual(summary["maximum_dc_error_v"], MAX_DC_ERROR_V)
        self.assertTrue(summary["all_pass"])

    def test_acquisition_spice_vs_rc_model(self):
        summary, trace = verify_acquisition()
        self.assertGreater(len(trace), 100)
        self.assertLess(summary["analytical_half_lsb_time_s"], summary["track_time_s"])
        self.assertLessEqual(summary["simulated_residual_lsb"], 0.5)
        self.assertAlmostEqual(summary["simulated_residual_lsb"], summary["analytical_residual_lsb"], places=5)
        self.assertTrue(summary["pass"])

    def test_acquisition_independent_r_c_corner_study(self):
        summary, rows = verify_acquisition_corners()
        self.assertEqual(summary["corners"], 4)
        self.assertEqual({row["case"] for row in rows}, {"LL", "LH", "HL", "HH"})
        self.assertEqual(max(rows, key=lambda row: row["baseline_residual_lsb"])["case"], "HH")
        self.assertGreater(summary["baseline_worst_residual_lsb"], 0.5)
        self.assertLess(summary["worst_half_lsb_time_s"], summary["revised_track_s"])
        self.assertLessEqual(summary["revised_worst_residual_lsb"], 0.5)
        self.assertEqual(summary["revised_passed"], 4)
        for row in rows:
            self.assertAlmostEqual(row["baseline_residual_lsb"], row["baseline_analytical_residual_lsb"], places=3)
            self.assertAlmostEqual(row["revised_residual_lsb"], row["revised_analytical_residual_lsb"], places=3)
        self.assertTrue(summary["pass"])


if __name__ == "__main__":
    unittest.main()

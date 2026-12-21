"""Verify a buffered RC sensor front end against ngspice and its transfer function."""

import argparse
import csv
import itertools
import json
import math
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Components:
    rs: float = 100.0
    r1: float = 3900.0
    c1: float = 100e-9
    r2: float = 3900.0
    c2: float = 100e-9

    def parameter_line(self):
        return ".param " + " ".join(f"{name.upper()}={value:g}" for name, value in vars(self).items())


NOMINAL = Components()
TOLERANCES = (0.20, 0.01, 0.05, 0.01, 0.05)
GAIN = 2.0
SAMPLE_RATE = 4000.0
PASSBAND_HZ = 100.0
NYQUIST_HZ = SAMPLE_RATE / 2
ALIAS_INTERFERER_HZ = SAMPLE_RATE - PASSBAND_HZ
ALIAS_INTERFERER_PEAK_V = 0.1
ADC_REFERENCE_V = 3.3
ADC_BITS = 12
ADC_LSB_V = ADC_REFERENCE_V / (2 ** ADC_BITS)
MAX_ALIAS_LSB = 4.0
MAX_PASSBAND_LOSS_DB = 0.65
MIN_NYQUIST_ATTENUATION_DB = 26.0
MAX_COMPLEX_ERROR = 1e-7
MAX_DC_ERROR_V = 1e-7
DECK = Path(__file__).resolve().parent / "spice" / "anti_alias.cir"
ACQUISITION_DECK = DECK.with_name("adc_acquisition.cir")
ACQUISITION_STEP_V = 2.4
ACQUISITION_RESISTANCE_OHM = 1000.0
ACQUISITION_CAPACITANCE_F = 20e-12
ACQUISITION_TRACK_S = 200e-9
ACQUISITION_CORNER_TRACK_S = 280e-9
ACQUISITION_R_C_TOLERANCE = 0.20


def response(frequency_hz, components=NOMINAL):
    """Closed-form complex voltage gain of the two isolated RC poles."""
    s = 2j * math.pi * frequency_hz
    tau1 = (components.rs + components.r1) * components.c1
    tau2 = components.r2 * components.c2
    return GAIN / ((1 + s * tau1) * (1 + s * tau2))


def attenuation_db(gain):
    return -20 * math.log10(abs(gain) / GAIN)


def corners():
    values = tuple(vars(NOMINAL).values())
    for signs in itertools.product((-1, 1), repeat=len(values)):
        parts = Components(*(value * (1 + sign * tolerance)
                             for value, sign, tolerance in zip(values, signs, TOLERANCES)))
        yield "".join("L" if sign < 0 else "H" for sign in signs), parts


def _read_vectors(path, columns):
    with path.open(encoding="utf-8") as source:
        header = source.readline().strip().split()
        if len(header) != columns:
            raise ValueError(f"Unexpected ngspice vector header in {path.name}: {header}")
        rows = [tuple(map(float, line.split())) for line in source if line.strip()]
    if not rows or any(len(row) != columns or not all(map(math.isfinite, row)) for row in rows):
        raise ValueError(f"Expected finite ngspice vectors in {path.name}")
    return rows


def simulate(components=NOMINAL, executable="ngspice"):
    """Run the same executable circuit with one set of component values."""
    nominal_line = NOMINAL.parameter_line()
    template = DECK.read_text(encoding="utf-8")
    if template.count(nominal_line) != 1:
        raise ValueError("Netlist nominal parameters disagree with the analysis model.")
    with tempfile.TemporaryDirectory(prefix="anti-alias-") as work:
        directory = Path(work)
        deck_file = directory / "front_end.cir"
        deck_file.write_text(template.replace(nominal_line, components.parameter_line()), encoding="utf-8")
        run = subprocess.run([executable, "-b", deck_file.name], cwd=directory,
                             capture_output=True, text=True, timeout=30, check=False)
        if run.returncode or not (directory / "response.dat").exists() or not (directory / "dc.dat").exists():
            raise RuntimeError(f"ngspice failed ({run.returncode}):\n{run.stdout}\n{run.stderr}")
        ac = _read_vectors(directory / "response.dat", 3)
        dc = _read_vectors(directory / "dc.dat", 2)
    if len(ac) != 2000 or any(frequency != 10 * (index + 1) for index, (frequency, _, _) in enumerate(ac)):
        raise ValueError("ngspice AC sweep did not return the required 10 Hz grid.")
    if len(dc) != 13 or any(not math.isclose(voltage, index / 10, abs_tol=1e-8)
                            for index, (voltage, _) in enumerate(dc)):
        raise ValueError("ngspice DC sweep did not return the required 0–1.2 V grid.")
    return {frequency: complex(real, imaginary) for frequency, real, imaginary in ac}, dc


def analyze_case(label, components, executable="ngspice"):
    ac, dc = simulate(components, executable)
    errors = [abs(value - response(frequency, components)) for frequency, value in ac.items()]
    passband_loss = attenuation_db(ac[PASSBAND_HZ])
    nyquist_attenuation = attenuation_db(ac[NYQUIST_HZ])
    alias_attenuation = attenuation_db(ac[ALIAS_INTERFERER_HZ])
    alias_peak_v = ALIAS_INTERFERER_PEAK_V * abs(ac[ALIAS_INTERFERER_HZ])
    alias_peak_lsb = alias_peak_v / ADC_LSB_V
    dc_error = max(abs(output - GAIN * voltage) for voltage, output in dc)
    summary = {
        "case": label,
        **vars(components),
        "passband_loss_db": passband_loss,
        "nyquist_attenuation_db": nyquist_attenuation,
        "alias_3900hz_attenuation_db": alias_attenuation,
        "alias_peak_v": alias_peak_v,
        "alias_peak_lsb": alias_peak_lsb,
        "analytic_passband_loss_db": attenuation_db(response(PASSBAND_HZ, components)),
        "analytic_nyquist_attenuation_db": attenuation_db(response(NYQUIST_HZ, components)),
        "maximum_complex_gain_error": max(errors),
        "maximum_dc_error_v": dc_error,
        "passes": (passband_loss <= MAX_PASSBAND_LOSS_DB
                   and nyquist_attenuation >= MIN_NYQUIST_ATTENUATION_DB
                   and alias_peak_lsb <= MAX_ALIAS_LSB
                   and max(errors) <= MAX_COMPLEX_ERROR and dc_error <= MAX_DC_ERROR_V),
    }
    return summary, ac


def acquisition_response(time_s, resistance_ohm=ACQUISITION_RESISTANCE_OHM,
                         capacitance_f=ACQUISITION_CAPACITANCE_F):
    """One-pole settling of an initially discharged sampling capacitor."""
    tau = resistance_ohm * capacitance_f
    return -ACQUISITION_STEP_V * math.expm1(-time_s / tau)


def verify_acquisition(executable="ngspice", *, resistance_ohm=ACQUISITION_RESISTANCE_OHM,
                       capacitance_f=ACQUISITION_CAPACITANCE_F, track_s=ACQUISITION_TRACK_S):
    """Conditional worst-step experiment for an ideal ADC track path."""
    if not all(math.isfinite(value) and value > 0 for value in (resistance_ohm, capacitance_f, track_s)):
        raise ValueError("Acquisition resistance, capacitance and track duration must be finite and positive.")
    template = ACQUISITION_DECK.read_text(encoding="utf-8")
    substitutions = {
        "Rtrack ideal sample 1k": f"Rtrack ideal sample {resistance_ohm:.12g}",
        "Csample sample 0 20p IC=0": f"Csample sample 0 {capacitance_f:.12g} IC=0",
        "tran 0.1n 200n 0 0.1n uic": f"tran 0.1n {track_s:.12g} 0 0.1n uic",
    }
    for original, replacement in substitutions.items():
        if template.count(original) != 1:
            raise ValueError(f"Acquisition deck no longer contains expected source line {original!r}")
        template = template.replace(original, replacement)
    with tempfile.TemporaryDirectory(prefix="adc-settling-") as work:
        directory = Path(work)
        deck = directory / ACQUISITION_DECK.name
        deck.write_text(template, encoding="utf-8")
        run = subprocess.run([executable, "-b", deck.name], cwd=directory,
                             capture_output=True, text=True, timeout=30, check=False)
        if run.returncode or not (directory / "acquisition.dat").exists():
            raise RuntimeError(f"ngspice acquisition simulation failed:\n{run.stdout}\n{run.stderr}")
        rows = _read_vectors(directory / "acquisition.dat", 2)
    final_time, final_voltage = rows[-1]
    if not math.isclose(final_time, track_s, rel_tol=1e-8):
        raise ValueError("Acquisition experiment did not reach the specified track duration.")
    residual_lsb = abs(ACQUISITION_STEP_V - final_voltage) / ADC_LSB_V
    def analytical_voltage(time):
        return acquisition_response(time, resistance_ohm, capacitance_f)

    analytical_residual_lsb = abs(ACQUISITION_STEP_V - analytical_voltage(final_time)) / ADC_LSB_V
    max_error_v = max(abs(voltage - analytical_voltage(time)) for time, voltage in rows)
    result = {
        "step_v": ACQUISITION_STEP_V,
        "track_resistance_ohm": resistance_ohm,
        "sample_capacitance_f": capacitance_f,
        "track_time_s": track_s,
        "analytical_half_lsb_time_s": (resistance_ohm * capacitance_f
                                        * math.log(ACQUISITION_STEP_V / (0.5 * ADC_LSB_V))),
        "maximum_residual_lsb": 0.5,
        "simulated_residual_lsb": residual_lsb,
        "analytical_residual_lsb": analytical_residual_lsb,
        "maximum_waveform_error_v": max_error_v,
        "pass": residual_lsb <= 0.5 and max_error_v <= 1e-5,
    }
    trace = [{"time_s": time, "spice_voltage_v": voltage,
              "analytical_voltage_v": analytical_voltage(time)} for time, voltage in rows]
    return result, trace


def verify_acquisition_corners(executable="ngspice"):
    """Evaluate the original and revised track intervals at independent R/C corners."""
    corners = []
    for r_sign, c_sign in itertools.product((-1, 1), repeat=2):
        r = ACQUISITION_RESISTANCE_OHM * (1 + r_sign * ACQUISITION_R_C_TOLERANCE)
        c = ACQUISITION_CAPACITANCE_F * (1 + c_sign * ACQUISITION_R_C_TOLERANCE)
        baseline, _ = verify_acquisition(executable, resistance_ohm=r, capacitance_f=c)
        revised, _ = verify_acquisition(executable, resistance_ohm=r, capacitance_f=c,
                                        track_s=ACQUISITION_CORNER_TRACK_S)
        corners.append({
            "case": ("H" if r_sign > 0 else "L") + ("H" if c_sign > 0 else "L"),
            "track_resistance_ohm": r, "sample_capacitance_f": c,
            "half_lsb_time_s": revised["analytical_half_lsb_time_s"],
            "baseline_residual_lsb": baseline["simulated_residual_lsb"],
            "baseline_analytical_residual_lsb": baseline["analytical_residual_lsb"],
            "baseline_pass": baseline["pass"],
            "revised_residual_lsb": revised["simulated_residual_lsb"],
            "revised_analytical_residual_lsb": revised["analytical_residual_lsb"],
            "revised_pass": revised["pass"],
            "maximum_waveform_error_v": max(baseline["maximum_waveform_error_v"],
                                            revised["maximum_waveform_error_v"]),
        })
    summary = {
        "corners": len(corners),
        "independent_r_c_tolerance_fraction": ACQUISITION_R_C_TOLERANCE,
        "baseline_track_s": ACQUISITION_TRACK_S,
        "revised_track_s": ACQUISITION_CORNER_TRACK_S,
        "worst_half_lsb_time_s": max(row["half_lsb_time_s"] for row in corners),
        "baseline_worst_residual_lsb": max(row["baseline_residual_lsb"] for row in corners),
        "baseline_passed": sum(row["baseline_pass"] for row in corners),
        "revised_worst_residual_lsb": max(row["revised_residual_lsb"] for row in corners),
        "revised_passed": sum(row["revised_pass"] for row in corners),
        "pass": all(row["revised_pass"] and row["maximum_waveform_error_v"] <= 1e-5 for row in corners),
    }
    return summary, corners


def verify(executable="ngspice"):
    measurements = []
    nominal, nominal_ac = analyze_case("nominal", NOMINAL, executable)
    measurements.append(nominal)
    corner_curves = []
    for label, components in corners():
        result, ac = analyze_case(label, components, executable)
        measurements.append(result)
        corner_curves.append(ac)

    sweep = []
    for frequency, nominal_gain in nominal_ac.items():
        corner_losses = [attenuation_db(curve[frequency]) for curve in corner_curves]
        sweep.append({"frequency_hz": frequency,
                      "nominal_attenuation_db": attenuation_db(nominal_gain),
                      "analytic_attenuation_db": attenuation_db(response(frequency)),
                      "minimum_corner_attenuation_db": min(corner_losses),
                      "maximum_corner_attenuation_db": max(corner_losses)})
    summary = {
        "cases": len(measurements),
        "tolerance_corners": len(corner_curves),
        "ac_points_per_case": len(nominal_ac),
        "maximum_allowed_passband_loss_db": MAX_PASSBAND_LOSS_DB,
        "minimum_required_nyquist_attenuation_db": MIN_NYQUIST_ATTENUATION_DB,
        "worst_passband_loss_db": max(case["passband_loss_db"] for case in measurements),
        "worst_nyquist_attenuation_db": min(case["nyquist_attenuation_db"] for case in measurements),
        "minimum_3900hz_alias_attenuation_db": min(case["alias_3900hz_attenuation_db"] for case in measurements),
        "assumed_alias_interferer_peak_v": ALIAS_INTERFERER_PEAK_V,
        "adc_lsb_v": ADC_LSB_V,
        "maximum_allowed_alias_lsb": MAX_ALIAS_LSB,
        "worst_alias_peak_v": max(case["alias_peak_v"] for case in measurements),
        "worst_alias_peak_lsb": max(case["alias_peak_lsb"] for case in measurements),
        "maximum_complex_gain_error": max(case["maximum_complex_gain_error"] for case in measurements),
        "maximum_dc_error_v": max(case["maximum_dc_error_v"] for case in measurements),
        "all_pass": all(case["passes"] for case in measurements),
    }
    return summary, measurements, sweep


def _write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice", help="ngspice executable or path")
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    if not shutil.which(args.ngspice):
        parser.error("ngspice executable was not found")
    summary, measurements, sweep = verify(args.ngspice)
    acquisition, acquisition_trace = verify_acquisition(args.ngspice)
    acquisition_corners, acquisition_corner_rows = verify_acquisition_corners(args.ngspice)
    summary["adc_acquisition_study"] = acquisition
    summary["adc_acquisition_corner_study"] = acquisition_corners
    summary["all_pass"] &= acquisition["pass"] and acquisition_corners["pass"]
    args.output.mkdir(exist_ok=True, parents=True)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    _write_csv(args.output / "corners.csv", measurements)
    _write_csv(args.output / "ac_sweep.csv", sweep)
    _write_csv(args.output / "acquisition.csv", acquisition_trace)
    _write_csv(args.output / "acquisition_corners.csv", acquisition_corner_rows)
    print(json.dumps(summary, indent=2))
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

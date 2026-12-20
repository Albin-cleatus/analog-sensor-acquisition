"""Plot the verified nominal response and tolerance corner envelope."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from verify import MIN_NYQUIST_ATTENUATION_DB, MAX_PASSBAND_LOSS_DB, NYQUIST_HZ, PASSBAND_HZ


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("results/ac_sweep.csv"))
    parser.add_argument("--output", type=Path, default=Path("results/response.png"))
    args = parser.parse_args()
    with args.input.open(encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    frequency = [float(row["frequency_hz"]) for row in rows]
    nominal = [float(row["nominal_attenuation_db"]) for row in rows]
    analytic = [float(row["analytic_attenuation_db"]) for row in rows]
    lower = [float(row["minimum_corner_attenuation_db"]) for row in rows]
    upper = [float(row["maximum_corner_attenuation_db"]) for row in rows]

    fig, (wide, zoom) = plt.subplots(1, 2, figsize=(10.5, 4.2), constrained_layout=True)
    for axis in (wide, zoom):
        axis.fill_between(frequency, lower, upper, color="#88b9d4", alpha=0.5, label="32-corner envelope")
        axis.plot(frequency, nominal, color="#174e78", linewidth=2, label="ngspice nominal")
        axis.plot(frequency, analytic, color="#d35f33", linestyle="--", linewidth=1.1, label="Closed-form nominal")
        axis.set_xlabel("Frequency (Hz)")
        axis.set_ylabel("Attenuation from DC gain (dB)")
        axis.grid(True, alpha=0.2)
    wide.set_title("Full swept response")
    wide.set_xscale("log")
    wide.set_xlim(frequency[0], frequency[-1])
    wide.axvline(NYQUIST_HZ, color="#707070", linestyle=":")
    wide.hlines(MIN_NYQUIST_ATTENUATION_DB, NYQUIST_HZ, frequency[-1], colors="#707070", linestyles=":", label="Stopband minimum")
    wide.legend(fontsize=8)
    zoom.set_title("Sensor passband")
    zoom.set_xlim(10, 130)
    zoom.set_ylim(0, 0.95)
    zoom.axvline(PASSBAND_HZ, color="#707070", linestyle=":")
    zoom.hlines(MAX_PASSBAND_LOSS_DB, 10, PASSBAND_HZ, colors="#707070", linestyles=":", label="Passband maximum")
    zoom.legend(fontsize=8)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()

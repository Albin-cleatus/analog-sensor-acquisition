# Analog sensor acquisition and anti-alias filter study

[![Analog verification](https://github.com/Albin-cleatus/analog-sensor-acquisition/actions/workflows/verify.yml/badge.svg)](https://github.com/Albin-cleatus/analog-sensor-acquisition/actions/workflows/verify.yml) [![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A two-pole analog low-pass front-end design for a slow sensor sampled by a 4 ksample/s ADC. The project compares a SPICE circuit against its closed-form complex transfer function at the nominal component values and all 32 tolerance corners. It demonstrates circuit design, sampling constraints, tolerance analysis and reproducible verification.

![Simulated attenuation and tolerance limits](results/response.png)

## Design requirements

| Parameter | Target / assumption |
|---|---:|
| Sensor range | 0–1.2 V |
| Nominal sensor source resistance | 100 Ω (±20%) |
| Signal bandwidth | DC–100 Hz |
| Sampling rate | 4,000 samples/s |
| Nyquist frequency | 2 kHz |
| DC voltage gain | 2 V/V |
| Passband attenuation relative to DC gain | ≤ 0.65 dB through 100 Hz |
| Stopband attenuation relative to DC gain | ≥ 26 dB from 2 kHz |
| Illustrative ADC | 0–3.3 V, 12-bit |
| Conditional interferer budget | 100 mV peak at 3.9 kHz aliases to ≤ 4 ADC LSB peak |
| Conditional ADC track settling | ≤ 0.5 LSB at 200 ns nominal or 280 ns across assumed track R/C corners |

The 2 V/V gain maps the sensor's nominal voltage range to 0–2.4 V and leaves 0.9 V from its upper endpoint to the reference rail. Ideal DC gain is checked by sweeping the sensor source over its range. Practical output swing, ADC input current and settling require device-specific validation.

## Circuit and calculations

```text
                        unity buffer                        gain x2
 sensor ── Rs ── R1 ──●───────────── R2 ──●────────────────────── ADC
                     │                   │
                     C1                  C2
                     │                   │
                    GND                 GND
```

| Component | Nominal | Independent tolerance |
|---|---:|---:|
| Rs (sensor Thevenin resistance) | 100 Ω | ±20% |
| R1, R2 | 3.9 kΩ each | ±1% each |
| C1, C2 | 100 nF each | ±5% each |

The first buffer isolates the poles. The final ideal amplifier doubles the voltage. Both are voltage-controlled voltage sources in the [ngspice circuit](spice/anti_alias.cir).

For complex frequency `s = j × 2πf`, the transfer function is

$$ H(s) = \frac{2}{(1+s(R_s+R_1)C_1)(1+sR_2C_2)} $$

The nominal time constants are 400 μs and 390 μs, giving individual pole frequencies of approximately 398 and 408 Hz. The overall response rolls off at 40 dB/decade at frequencies much higher than both poles. All reported attenuation values are relative to the DC gain of two.

$$ A(f) = -20\log_{10}\left(\frac{|H(j2\pi f)|}{2}\right) $$

For any positive component values in this model, attenuation increases monotonically with frequency and either time constant. Checking 100 Hz with all high-valued components therefore bounds the passband, while checking 2 kHz with all low-valued components bounds the stopband. The remaining 30 corners exercise independent combinations of resistances and capacitances.

## Verification results

Results below were generated with ngspice 42 and Python 3.12 using 2,000 AC points from 10 Hz to 20 kHz and 13 DC points from 0 to 1.2 V per case. The Python analytical model independently computes the complex voltage gain at every simulated frequency. The verification checks complex gain, covering both magnitude and phase. The permitted complex error is 10⁻⁷ V/V and the permitted DC voltage error is 10⁻⁷ V.

| Measurement | Nominal | Worst corner | Limit | Status |
|---|---:|---:|---:|---|
| Passband attenuation at 100 Hz | 0.519 dB | 0.585 dB | ≤ 0.65 dB | Pass |
| Attenuation at 2 kHz | 28.177 dB | 27.115 dB | ≥ 26 dB | Pass |
| Attenuation at 3.9 kHz | 39.525 dB | 38.430 dB | Reported | Measured |
| 100 mV interferer alias at 100 Hz | 2.622 LSB | 2.974 LSB | ≤ 4 LSB | Pass |
| Absolute complex gain error | 5.87 × 10⁻⁹ V/V | 6.81 × 10⁻⁹ V/V | ≤ 10⁻⁷ V/V | Pass |
| DC transfer error | 0 V | 0 V | ≤ 10⁻⁷ V | Pass |

All 33 cases passed the stated numerical and frequency-response requirements. The results can be examined in [summary.json](results/summary.json), [corners.csv](results/corners.csv) and [ac_sweep.csv](results/ac_sweep.csv). The corner codes represent the independent low/high values of `Rs`, `R1`, `C1`, `R2`, `C2` in that order.

### Aliasing implication

At 4 ksample/s, 3.9 kHz is the lowest frequency above Nyquist that folds into the DC–100 Hz sensor band. In the least attenuating tolerance corner, a 100 mV-peak sensor interferer produces 2.396 mV-peak at the ADC input (including the DC gain of two). For an ideal 3.3 V, 12-bit ADC the code width is 0.806 mV, so the worst alias amplitude is 2.974 LSB. The conditional acceptance limit is 4 LSB (3.223 mV peak). More demanding error budgets, larger interferers or multiple interferers require stronger attenuation, reduced interfering amplitude, or a higher sampling rate combined with digital filtering and decimation.

### Conditional ADC track settling experiment

A separate [transient SPICE circuit](spice/adc_acquisition.cir) investigates an already-settled ideal driver connected to an initially discharged 20 pF ADC sampling capacitor through 1 kΩ (assumed total driver isolation plus switch resistance), for a 200 ns track interval. The 2.4 V transition spans the sensor circuit's entire output range. The single-pole time constant is 20 ns and the predicted capacitor voltage is `2.4 × (1 − exp(−t / 20 ns))`. This yields 173.85 ns to enter the half-LSB error bound.

| Settling result | Simulated | Analytical | Requirement |
|---|---:|---:|---:|
| Error at 200 ns | 0.13524 LSB | 0.13524 LSB | ≤ 0.5 LSB |
| Max voltage difference over the trace | 1.783 μV | — | ≤ 10 μV |

The conditional track study passes; its complete trace is in [acquisition.csv](results/acquisition.csv). Actual ADC input and driver settling parameters must be selected and verified on the implemented circuit. The front-end's slower RC signal response and a practical amplifier's finite bandwidth, output impedance and stability can add error beyond this simplified acquisition path.

The nominal settling result leaves less margin when track-path parameters vary. An independent ±20% tolerance on the assumed total track resistance (800–1200 Ω) and sample capacitance (16–24 pF) gives a worst-case time constant of 28.8 ns. Its calculated half-LSB settling time is 250.34 ns. The original 200 ns track interval fails the high-R/high-C corner with 2.872 LSB of residual error. A revised 280 ns interval is verified against all four independent R/C corner combinations.

| Corner result | Original 200 ns | Revised 280 ns |
|---|---:|---:|
| Passing R/C corner cases | 3/4 | 4/4 |
| Worst residual error | 2.872 LSB | 0.179 LSB |

Both intervals are simulated at every corner and compared with the closed-form RC response. The [corner measurements](results/acquisition_corners.csv) retain the failing original case and quantify the improved timing margin. The revised interval is a conditional design choice for the assumed resistance/capacitance limits, so selection of an actual ADC and amplifier still requires their electrical specifications and board measurements.

## Reproduce

Install Python 3.12 and ngspice (Ubuntu or WSL):

```bash
sudo apt-get update
sudo apt-get install -y ngspice python3-venv
git clone https://github.com/Albin-cleatus/analog-sensor-acquisition.git
cd analog-sensor-acquisition
python3 -m unittest discover -s tests -v
python3 verify.py --output verified
```

`verify.py` uses the Python standard library and returns a nonzero exit code when a requirement fails. A standalone nominal SPICE run is also available with `(cd spice && ngspice -b anti_alias.cir)` (writes `response.dat` and `dc.dat` inside `spice/`).

To generate the plot from the verification CSV:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-plot.txt
python plot.py --input verified/ac_sweep.csv --output verified/response.png
```

The CI workflow runs all tests, regenerates the tables and plot, and publishes them as the `analog-verification-results` workflow artifact. The checked-in results are a snapshot of the local simulation and remain available without running tools.

## Engineering limitations

- This is an ideal-buffer design study. Finite gain, bandwidth, slew rate, noise, bias current and rail headroom of a selected op-amp are outside the model.
- The separate ADC settling study uses an assumed track resistance and capacitance with an ideal settled voltage source. Real ADC acquisition time, sampling kickback, dynamic drive and stability must be evaluated against the selected ADC and buffer datasheets.
- No component temperature drift, ESR, parasitics, PCB layout or electromagnetic coupling is modeled. The tolerance analysis assumes independent bounded values and applies only to the stated component ranges.
- The simulation evaluates linear transfer and ideal DC mapping. PCB construction, instrument measurements and product qualification remain future work.

## License

[MIT License](LICENSE). Author: Albin Cleatus.

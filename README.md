# OFDM Transmit-only

[English](README.md) | [中文](README_zh.md)

OFDM waveform generation and UHD transmission; no RX chain is shipped.

> **Note**: This tool is a signal transmitter used for receiver experiments on the Spectramind platform. It is only intended to generate the transmit signals required for these experiments; the tool itself has no special significance and no standalone use.

## Requirements

- Python >= 3.8
- System UHD Python bindings (required for hardware TX/RX; provided by system packages on JetPack, cannot be installed via pip):
  `sudo apt install python3-uhd`
- Third-party Python libraries (installable via pip, see `requirements.txt`):
  `numpy`, `scipy`, `PyQt5`, `pyqtgraph`
- Precompiled `.so` extensions require CPython 3.10, aarch64-linux on the target machine (must match the build environment)

## Installation

Run in this directory (either one):

```bash
python3 -m pip install -r requirements.txt
python3 -m pip install -e .
```

After installation, check that dependencies are complete (printing `dependencies OK` is sufficient):

```bash
python3 -c "import numpy, scipy, PyQt5, pyqtgraph, uhd; print('dependencies OK')"
```

## Running

```bash
python3 app.py       # or after installing as a package: ofdm-tx
```

After connecting the USRP, the UI automatically scans and lists UHD devices:

1. Select a device in the device drop-down (if the list is empty, click "Refresh" to rescan);
2. Set modulation scheme, pilot pattern, center frequency, sample rate, and TX gain;
3. Click "Apply & Rebuild" to apply the settings;
4. Click "Start TX" to start transmitting, and "Stop TX" to stop.

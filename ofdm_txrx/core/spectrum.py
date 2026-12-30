"""FFT helpers shared by the TX and RX spectrum displays."""

from __future__ import annotations

from typing import Tuple

import numpy as np


_WINDOWS = {
    "hann": np.hanning,
    "hamming": np.hamming,
    "blackman": np.blackman,
    "rect": np.ones,
    "rectangular": np.ones,
    "boxcar": np.ones,
}


def window_values(name: str, nfft: int) -> np.ndarray:
    """Return a window of ``nfft`` samples."""
    key = str(name).lower()
    if key not in _WINDOWS:
        raise ValueError(
            f"unsupported window {name!r}; choose from {sorted(_WINDOWS)}"
        )
    return np.asarray(_WINDOWS[key](nfft), dtype=np.float64)


def compute_spectrum(
    samples: np.ndarray,
    nfft: int = 1024,
    rate: float = 7.68e6,
    window: str = "hann",
    latest: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute a shifted, normalized dBFS spectrum.

    Args:
        samples: 1-D complex baseband samples.
        nfft: FFT length.
        rate: Sample rate in Hz.
        window: ``hann``, ``hamming``, ``blackman`` or ``rect``.
        latest: Select the newest ``nfft`` samples (zero-padding at the
            front when short). By default the oldest samples are used and
            short inputs are tiled, matching the reference TX plot.

    Returns:
        ``(frequency_offsets_hz, power_dbfs)``. A full-scale complex tone
        aligned to an FFT bin is approximately 0 dBFS.
    """
    nfft = int(nfft)
    if nfft <= 0:
        raise ValueError("nfft must be positive")
    rate = float(rate)
    if rate <= 0:
        raise ValueError("rate must be positive")

    values = np.asarray(samples, dtype=np.complex128).ravel()
    if values.size == 0:
        raise ValueError("samples must be non-empty")

    if values.size < nfft:
        if latest:
            padded = np.zeros(nfft, dtype=np.complex128)
            padded[-values.size:] = values
            values = padded
        else:
            repeats = int(np.ceil(nfft / values.size))
            values = np.tile(values, repeats)[:nfft]
    elif latest:
        values = values[-nfft:]
    else:
        values = values[:nfft]

    win = window_values(window, nfft)
    norm = float(np.sum(win)) ** 2
    if norm <= 0:
        raise ValueError("window has zero coherent gain")

    spectrum = np.fft.fftshift(np.fft.fft(values * win))
    power = (np.abs(spectrum) ** 2) / norm
    power_dbfs = 10.0 * np.log10(np.maximum(power, 1e-20))
    offsets = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / rate))
    return offsets, power_dbfs

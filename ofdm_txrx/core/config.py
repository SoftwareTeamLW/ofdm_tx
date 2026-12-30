"""Runtime configuration shared by the GUI, headless paths and the RX chain.

``AppConfig`` lives in the ``core`` layer so ``ofdm_txrx.rx`` can type its
processors without importing the application layer; command-line parsing
stays in :mod:`ofdm_txrx.app.config`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Optional

from ofdm_txrx._profile import LINK_MODES
from ofdm_txrx.core.const import NN_PROVIDER_CHOICES
from ofdm_txrx.core.dsp_utils import MODULATION_CONFIG, PILOT_CONFIGS
from ofdm_txrx.core.geometry import OFDMGeometry


def device_identity(args: str) -> str:
    """Normalise a UHD device address for "same device" comparisons.

    A ``serial=`` token is the most reliable identity; otherwise the whole
    argument string is compared case-insensitively.
    """
    text = str(args or "").strip()
    for token in text.replace(",", " ").split():
        name, _, value = token.partition("=")
        if name.strip().lower() == "serial" and value.strip():
            return f"serial:{value.strip().lower()}"
    return text.lower()


@dataclass
class AppConfig:
    """Runtime configuration shared by the GUI and headless entry points."""

    modulation: str = "16QAM"
    pilot_config: str = "2_pilots_A"
    pilot_seed: int = 0
    payload_seed: int = 42

    # TX normalisation (same as the reference project's TX_Scale)
    tx_scale: float = 0.7

    # Synchroniser / processing
    k_frames: int = 5
    process_window_frames: int = 10
    process_hz: float = 5.0
    tau: float = 0.7
    valid_ratio_threshold: float = 0.9

    # Scheme B (superframe sync header).  Off by default so the existing
    # cross-frame pilot synchroniser remains the default path.
    sync_header: bool = False
    sync_header_seed: int = 0
    header_metric_threshold: float = 0.25
    header_valid_ratio_threshold: float = 0.4
    header_measure_frames: int = 4

    # DeepRx neural receiver (ONNX Runtime / TensorRT path).
    # Enabled by default so every RX run compares LMMSE and DeepRx.
    nn_enabled: bool = True
    nn_checkpoint: str = ""          # "" -> bundled publication checkpoint
    nn_provider: str = "cuda"        # cpu | cuda | tensorrt
    nn_warmup: int = 1

    # UHD options
    link_mode: str = "loopback"
    device_args: str = ""  # fallback / loopback device
    tx_device_args: str = ""
    rx_device_args: str = ""
    freq: float = 5.8e9
    bandwidth: float = 0.0  # 0 -> the target/DSP sample rate
    # TX/RX target (DSP) sample rates in Hz.  0 -> geometry.fs.  These
    # define the OFDM numerology and the air-interface timing: frame
    # length, CP, sync-header length and the synchroniser's Hz conversions
    # all live in this rate domain.
    tx_sample_rate: float = 0.0
    rx_sample_rate: float = 0.0
    # TX hardware DAC rate in Hz; 0 -> tx_sample_rate.  When the device
    # cannot produce the target rate exactly (e.g. 200 MHz / 26 =
    # 7.6923 MHz instead of 7.68 MHz), the TX source resamples the
    # target-rate waveform to the rate UHD actually applied, so the
    # air-interface timing stays at the target rate.
    tx_hardware_rate: float = 0.0
    # Diagnostic LO offset for the TX tune request: UHD splits it into
    # frontend/LO frequency = freq + offset and DSP/NCO = -offset, so the
    # final carrier remains at ``freq``.  0 uses no offset.
    tx_lo_offset: float = 0.0
    tx_gain: float = 60.0
    rx_gain: float = 30.0
    tx_antenna: str = "TX/RX"
    rx_antenna: str = "RX2"
    channel: int = 0
    uhd_block_frames: int = 50
    # Quiet lead-in (seconds) sent before the real payload so the X410 FPGA
    # ingress and UHD flow control settle; the startup burst that would
    # otherwise drop packets (TX seq_error) lands in this silence instead of
    # in the real data.
    tx_settle_s: float = 2.0

    # Headless
    windows: int = 20
    strict: bool = False
    json_output: Optional[str] = None

    # RX gain sweep (headless; the GUI has its own dialog)
    rx_gain_sweep: str = ""
    sweep_settle_s: float = 0.5
    sweep_warmup_s: float = 1.0
    sweep_dwell_s: float = 10.0
    sweep_windows: int = 0
    sweep_windows_timeout_s: float = 0.0
    sweep_output: str = ""
    sweep_plot: bool = True

    geometry: OFDMGeometry = field(default_factory=OFDMGeometry)

    def __post_init__(self) -> None:
        self.link_mode = str(self.link_mode).strip().lower()
        if self.link_mode not in LINK_MODES:
            raise ValueError(
                f"unsupported link_mode {self.link_mode!r}; "
                f"choose from {LINK_MODES}")
        # Resolve sample rates before the remaining validation.  The RX rate
        # is authoritative for DSP geometry (synchroniser, CFO in Hz, etc.);
        # the TX and RX target rates must match because both sides use the
        # same fixed OFDM numerology.  The TX hardware rate may differ: the
        # transmitter resamples the target-rate waveform before the DAC.
        fs = float(self.geometry.fs)
        if self.rx_sample_rate <= 0:
            self.rx_sample_rate = fs
        if self.tx_sample_rate <= 0:
            self.tx_sample_rate = self.rx_sample_rate
        self.tx_sample_rate = float(self.tx_sample_rate)
        self.rx_sample_rate = float(self.rx_sample_rate)
        if not math.isfinite(self.tx_sample_rate) or self.tx_sample_rate <= 0:
            raise ValueError("tx_sample_rate must be a positive frequency")
        if not math.isfinite(self.rx_sample_rate) or self.rx_sample_rate <= 0:
            raise ValueError("rx_sample_rate must be a positive frequency")
        if self.tx_hardware_rate <= 0:
            self.tx_hardware_rate = self.tx_sample_rate
        self.tx_hardware_rate = float(self.tx_hardware_rate)
        if (not math.isfinite(self.tx_hardware_rate)
                or self.tx_hardware_rate <= 0):
            raise ValueError(
                "tx_hardware_rate must be a positive frequency")
        self.tx_lo_offset = float(self.tx_lo_offset)
        if (not math.isfinite(self.tx_lo_offset)
                or self.tx_lo_offset < 0):
            raise ValueError(
                "tx_lo_offset must be a non-negative frequency")
        if float(self.geometry.fs) != self.rx_sample_rate:
            # OFDMGeometry is frozen; replace() keeps the rest of the
            # numerology intact.
            self.geometry = replace(
                self.geometry, fs=self.rx_sample_rate)
        if (self.needs_tx and self.needs_rx
                and not math.isclose(
                    self.tx_sample_rate, self.rx_sample_rate,
                    rel_tol=1e-9, abs_tol=1e-6)):
            raise ValueError(
                "tx_sample_rate and rx_sample_rate are the target/DSP "
                "rates and must match; set tx_hardware_rate for a "
                "different TX DAC rate")
        if self.needs_tx:
            occupied = (
                self.geometry.n_subcarriers / self.geometry.n_fft
            ) * float(self.geometry.fs)
            if self.tx_hardware_rate < occupied:
                raise ValueError(
                    "tx_hardware_rate "
                    f"({self.tx_hardware_rate / 1e6:.6f} Msps) is below "
                    "the OFDM occupied bandwidth "
                    f"({occupied / 1e6:.6f} MHz); no resampler can "
                    "represent that signal at this DAC rate")

        self.modulation = str(self.modulation).upper()
        if self.modulation not in MODULATION_CONFIG:
            raise ValueError(
                f"unsupported modulation {self.modulation!r}; "
                f"choose from {tuple(MODULATION_CONFIG)}"
            )
        if self.pilot_config not in PILOT_CONFIGS:
            raise ValueError(
                f"unsupported pilot config {self.pilot_config!r}; "
                f"choose from {tuple(PILOT_CONFIGS)}"
            )
        if self.pilot_seed < 0 or self.payload_seed < 0:
            raise ValueError("pilot_seed and payload_seed must be non-negative")
        if not 0.0 < self.tx_scale <= 1.0:
            raise ValueError("tx_scale must be in (0, 1]")
        if self.k_frames < 1:
            raise ValueError("k_frames must be >= 1")
        if self.process_window_frames < self.k_frames + 2:
            raise ValueError(
                "process_window_frames must be >= k_frames + 2 "
                f"({self.k_frames + 2})"
            )
        if self.process_hz <= 0:
            raise ValueError("process_hz must be positive")
        if self.windows <= 0:
            raise ValueError("windows must be positive")
        if self.nn_provider not in NN_PROVIDER_CHOICES:
            raise ValueError(
                "nn_provider must be one of "
                f"{', '.join(NN_PROVIDER_CHOICES)}")
        if self.nn_warmup < 0:
            raise ValueError("nn_warmup must be non-negative")
        if self.tx_gain < 0 or self.rx_gain < 0:
            raise ValueError("tx_gain and rx_gain must be non-negative")
        if self.link_mode == "two_device":
            tx_args = self.effective_tx_device_args
            rx_args = self.effective_rx_device_args
            if not tx_args or not rx_args:
                raise ValueError(
                    "link_mode='two_device' needs explicit TX and RX "
                    "device args (--tx-device-args / --rx-device-args)")
            if device_identity(tx_args) == device_identity(rx_args):
                raise ValueError(
                    "link_mode='two_device' requires two different "
                    "devices; TX and RX resolved to the same device")
        if self.sweep_settle_s < 0 or self.sweep_warmup_s < 0:
            raise ValueError(
                "sweep settle/warm-up times must be non-negative")
        if self.sweep_dwell_s <= 0:
            raise ValueError("sweep dwell time must be positive")
        if self.sweep_windows < 0:
            raise ValueError("sweep window count must be non-negative")
        if self.sweep_windows_timeout_s < 0:
            raise ValueError(
                "sweep window timeout must be non-negative")
        if self.sync_header_seed < 0:
            raise ValueError("sync_header_seed must be non-negative")
        if not 0.0 <= self.header_metric_threshold <= 1.0:
            raise ValueError(
                "header_metric_threshold must be in [0, 1]")
        if not 0.0 <= self.header_valid_ratio_threshold <= 1.0:
            raise ValueError(
                "header_valid_ratio_threshold must be in [0, 1]")
        if self.header_measure_frames < 1:
            raise ValueError("header_measure_frames must be >= 1")
        if self.sync_header:
            header_len = 4 * 128 + 2 * (
                self.geometry.cp_length + self.geometry.n_fft)
            superframe_len = header_len + 16 * self.geometry.frame_len
            if self.window_samples < superframe_len:
                required = -(-superframe_len // self.geometry.frame_len)
                raise ValueError(
                    "scheme B needs a window of at least one full "
                    f"superframe: process_window_frames >= {required}")

    @property
    def effective_tx_device_args(self) -> str:
        return self.tx_device_args or self.device_args

    @property
    def effective_rx_device_args(self) -> str:
        return self.rx_device_args or self.device_args

    @property
    def needs_tx(self) -> bool:
        return self.link_mode in ("loopback", "two_device", "tx_only")

    @property
    def needs_rx(self) -> bool:
        return self.link_mode in ("loopback", "two_device", "rx_only")

    @property
    def window_samples(self) -> int:
        return self.process_window_frames * self.geometry.frame_len

    @property
    def min_acquisition_samples(self) -> int:
        if self.sync_header:
            # Wait for one full window so a header is guaranteed present.
            return self.window_samples
        return (self.k_frames + 2) * self.geometry.frame_len

    @property
    def effective_bandwidth(self) -> float:
        return self.bandwidth if self.bandwidth > 0 else self.geometry.fs

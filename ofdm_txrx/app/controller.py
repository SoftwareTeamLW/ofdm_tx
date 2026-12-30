"""Application controller: owns the reference sequence, source and processor."""

from __future__ import annotations

import math
import time
from dataclasses import replace
from typing import TYPE_CHECKING, Optional

import numpy as np

from ofdm_txrx.app.config import AppConfig
from ofdm_txrx.core.device import SampleSource, gain_mismatch, rate_mismatch
from ofdm_txrx.core.reference import TxSequence, build_tx_sequence
from ofdm_txrx.core.ring_buffer import ComplexRingBuffer

if TYPE_CHECKING:  # TX-only builds never import the RX chain.
    from ofdm_txrx.rx.processor import RxSnapshot

#: Startup RF-state check (loopback only).  The X410 occasionally comes up
#: with the TX chain in a state that radiates the same in-band OFDM signal
#: but with ~15 dB more wideband noise; the receiver then never locks, even
#: though reopening the same device decodes at BER 0.  The check samples the
#: live pipeline right after start and reopens the shared handle once.
STARTUP_CHECK_WINDOWS = 4
STARTUP_CHECK_INTERVAL_S = 0.12
STARTUP_CHECK_SETTLE_S = 0.15
#: Guard-to-in-band PSD ratio below which the window holds a real TX signal
#: rather than noise (healthy ~-30 dB, bad RF state ~-17 dB, noise ~0 dB).
STARTUP_SIGNAL_MARGIN_DB = -8.0
#: Times the device may be reopened before letting the bad state stand.
STARTUP_CHECK_ATTEMPTS = 2


def guard_band_ratio_db(samples: np.ndarray, fs: float) -> Optional[float]:
    """Return ``guard-band PSD - in-band PSD`` for one receive window.

    About -30 dB for a healthy loopback window, about -17 dB when the X410
    is in the bad TX state, and near 0 dB when nothing is transmitted.
    ``None`` when the window is too short to evaluate.
    """
    samples = np.asarray(samples)
    n_fft = 4096
    if samples.size < n_fft:
        return None
    window = np.hanning(n_fft)
    power = np.zeros(n_fft)
    count = 0
    for start in range(0, samples.size - n_fft + 1, n_fft):
        segment = samples[start:start + n_fft] * window
        power += np.abs(np.fft.fftshift(np.fft.fft(segment))) ** 2
        count += 1
    power = 10.0 * np.log10(np.maximum(power / max(count, 1), 1e-30))
    freqs = np.fft.fftshift(np.fft.fftfreq(n_fft, d=1.0 / float(fs)))
    # 312 of 512 subcarriers are active (+-0.30 fs); the guard band sits
    # between the signal edge and Nyquist.
    in_band = power[np.abs(freqs) <= 0.30 * float(fs)]
    guard = power[
        (np.abs(freqs) >= 0.39 * float(fs))
        & (np.abs(freqs) <= 0.50 * float(fs))]
    if in_band.size == 0 or guard.size == 0:
        return None
    return float(guard.mean() - in_band.mean())


class Controller:
    """Glue layer shared by the GUI and the headless entry point."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.geometry = config.geometry
        capacity = max(4 * config.window_samples, 1 << 18)
        self.ring = ComplexRingBuffer(capacity)

        self.sequence = self._build_sequence()
        self._neural = None
        self._neural_error: Optional[str] = None
        # A TX-only link has no RX chain: skip both the neural receiver and
        # the DSP processor so the process never needs onnxruntime/scipy-RX.
        if self.config.needs_rx and self.config.nn_enabled:
            self._neural, self._neural_error = self._try_build_neural()
        self.processor = self._build_processor()
        self._proc_worker = None
        self._sync_proc_worker()
        self._tx_source: Optional[SampleSource] = None
        self._rx_source: Optional[SampleSource] = None
        self._tx_source, self._rx_source = self._build_sources()
        self._running = False
        self._startup_checked = False
        self._startup_retries = 0
        self._startup_rf_state: Optional[str] = None

    def _close_proc_worker(self) -> None:
        worker = self._proc_worker
        self._proc_worker = None
        if worker is not None:
            try:
                worker.close()
            except Exception:
                pass

    def _sync_proc_worker(self) -> None:
        """(Re)create the out-of-process RX processor when possible.

        Only used while the traditional receiver runs alone: the neural
        receiver keeps its ONNX Runtime session in this process and is not
        fork-safe.
        """
        self._close_proc_worker()
        if self.processor is None or self._neural is not None:
            return
        try:
            from ofdm_txrx.rx.proc_worker import ProcessRxProcessor
            self._proc_worker = ProcessRxProcessor(self.processor)
        except Exception:
            self._proc_worker = None

    def _reset_startup_check(self) -> None:
        """Allow the RF-state check to run again for the next session."""
        self._startup_checked = False
        self._startup_retries = 0
        self._startup_rf_state = None

    # -- construction ----------------------------------------------------
    def _build_processor(self):
        """Build the RX processor, or ``None`` for a TX-only link."""
        if not self.config.needs_rx:
            return None
        from ofdm_txrx.rx.processor import RxProcessor

        return RxProcessor(self.sequence, self.config, neural=self._neural)

    def _build_sequence(self) -> TxSequence:
        return build_tx_sequence(
            modulation=self.config.modulation,
            pilot_config=self.config.pilot_config,
            pilot_seed=self.config.pilot_seed,
            payload_seed=self.config.payload_seed,
            geometry=self.geometry,
            tx_scale=self.config.tx_scale,
            sync_header=self.config.sync_header,
            header_seed=self.config.sync_header_seed,
        )

    def _build_sources(self) -> tuple[Optional[SampleSource],
                                      Optional[SampleSource]]:
        """Build the TX/RX sources required by ``config.link_mode``.

        ``loopback`` shares one ``MultiUSRP`` handle between both directions
        (required to run TX and RX concurrently on the same device).
        ``two_device`` opens one handle per device.  The one-sided modes
        leave the unused endpoint as ``None``.
        """
        fs = float(self.geometry.fs)
        # Target/DSP rates define the OFDM waveform and the air-interface
        # timing.  tx_hw_rate is what the DAC is asked to run; the TX source
        # resamples target -> actual DAC rate when they differ.
        tx_hw_rate = float(self.config.tx_hardware_rate or fs)
        rx_rate = float(self.config.rx_sample_rate or fs)
        common = dict(
            freq=self.config.freq,
            tx_lo_offset=self.config.tx_lo_offset,
            bandwidth=self.config.bandwidth,
            tx_gain=self.config.tx_gain,
            rx_gain=self.config.rx_gain,
            tx_antenna=self.config.tx_antenna,
            rx_antenna=self.config.rx_antenna,
            channel=self.config.channel,
            block_frames=self.config.uhd_block_frames,
            tx_settle_s=self.config.tx_settle_s,
            n_fft=self.geometry.n_fft,
        )
        mode = self.config.link_mode
        if mode == "loopback":
            # Only the loopback topology needs both directions; importing it
            # here keeps one-sided builds free of the other direction.
            from ofdm_txrx.app.loopback import UhdLoopbackSource

            source = UhdLoopbackSource(
                ring=self.ring,
                sequence=self.sequence,
                sample_rate=fs,
                tx_sample_rate=tx_hw_rate,
                rx_sample_rate=rx_rate,
                tx_dsp_sample_rate=fs,
                rx_dsp_sample_rate=fs,
                device_args=self.config.device_args,
                **common,
            )
            return source, source

        tx_source = None
        rx_source = None
        if self.config.needs_tx:
            from ofdm_txrx.tx.sources import UhdTxSource

            tx_source = UhdTxSource(
                sequence=self.sequence,
                sample_rate=tx_hw_rate,
                dsp_sample_rate=fs,
                device_args=self.config.effective_tx_device_args,
                **common,
            )
        if self.config.needs_rx:
            from ofdm_txrx.rx.sources import UhdRxSource

            rx_source = UhdRxSource(
                ring=self.ring,
                sample_rate=rx_rate,
                dsp_sample_rate=fs,
                device_args=self.config.effective_rx_device_args,
                **common,
            )
        return tx_source, rx_source

    def _try_build_neural(
        self,
        provider: Optional[str] = None,
        checkpoint: Optional[str] = None,
        warmup: Optional[int] = None,
    ):
        """Load DeepRx and warm it up; return ``(receiver, error)``."""
        neural = None
        try:
            from ofdm_txrx.rx.neural_receiver import NeuralReceiver

            provider = str(provider or self.config.nn_provider).lower()
            neural = NeuralReceiver(
                checkpoint=checkpoint or self.config.nn_checkpoint or None,
                provider=provider,
            )
            runs = self.config.nn_warmup if warmup is None else warmup
            frame = self.sequence.build_frame(0)
            neural.warmup(
                frame.pilot_grid,
                grid=frame.grid,
                runs=runs,
            )
            return neural, None
        except Exception as exc:  # GUI/headless decide how to report this
            if neural is not None:
                self._close_neural(neural)
            return None, f"{type(exc).__name__}: {exc}"

    @staticmethod
    def _close_neural(neural) -> None:
        """Release a detached neural receiver (TensorRT CUDA resources)."""
        closer = getattr(neural, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:
                pass

    # -- lifecycle -------------------------------------------------------
    @property
    def running(self) -> bool:
        """Whether the source side that defines this link is streaming.

        ``loopback``/``two_device``/``tx_only`` are driven by the TX
        endpoint; ``rx_only`` has no TX endpoint and follows RX.
        """
        if self.config.needs_tx:
            return self.tx_running
        return self.rx_running

    @property
    def neural(self):
        return self._neural

    @property
    def neural_info(self) -> dict:
        return dict(getattr(self._neural, "info", {}) or {})

    @property
    def neural_error(self) -> Optional[str]:
        return self._neural_error

    def set_neural_enabled(
        self,
        enabled: bool,
        provider: Optional[str] = None,
    ) -> Optional[str]:
        """Enable/disable DeepRx at runtime; return an error string on failure.

        The traditional receiver keeps running whether or not DeepRx loads,
        so a missing ONNX Runtime / checkpoint never breaks the main chain.
        """
        provider = str(provider or self.config.nn_provider).lower()
        if not enabled:
            previous = self._neural
            self._neural = None
            self._neural_error = None
            new_config = replace(
                self.config, nn_enabled=False, nn_provider=provider)
            new_config.__post_init__()
            self.config = new_config
            self.processor.set_neural(None)
            self._close_neural(previous)
            self._sync_proc_worker()
            return None

        if (self._neural is not None
                and provider == self.config.nn_provider):
            new_config = replace(
                self.config, nn_enabled=True, nn_provider=provider)
            new_config.__post_init__()
            self.config = new_config
            self.processor.set_neural(self._neural)
            self._sync_proc_worker()
            return None

        neural, error = self._try_build_neural(provider=provider)
        if error is not None:
            if self._neural is not None:
                # Keep the working model rather than losing comparison data.
                self._neural_error = error
                return error
            self._neural = None
            self._neural_error = error
            new_config = replace(
                self.config, nn_enabled=False, nn_provider=provider)
            new_config.__post_init__()
            self.config = new_config
            self.processor.set_neural(None)
            self._sync_proc_worker()
            return error

        previous = self._neural
        self._neural = neural
        self._neural_error = None
        new_config = replace(
            self.config, nn_enabled=True, nn_provider=provider)
        new_config.__post_init__()
        self.config = new_config
        self.processor.set_neural(neural)
        self._close_neural(previous)
        self._sync_proc_worker()
        return None

    @property
    def mode(self) -> str:
        return "match"

    @property
    def source(self) -> Optional[SampleSource]:
        """The RX source when present, else the TX source.

        Kept as a single object for compatibility with callers/tests that
        assign a fake source directly; the setter makes that object serve
        both endpoints.
        """
        return self._rx_source if self._rx_source is not None else self._tx_source

    @source.setter
    def source(self, value: SampleSource) -> None:
        self._tx_source = value
        self._rx_source = value

    @property
    def tx_source(self) -> Optional[SampleSource]:
        return self._tx_source

    @property
    def rx_source(self) -> Optional[SampleSource]:
        return self._rx_source

    @property
    def tx_running(self) -> bool:
        return bool(getattr(self._tx_source, "running", False))

    @property
    def rx_running(self) -> bool:
        return bool(getattr(self._rx_source, "running", False))

    @property
    def tx_error(self) -> Optional[str]:
        return getattr(self._tx_source, "error", None)

    @property
    def rx_error(self) -> Optional[str]:
        return getattr(self._rx_source, "error", None)

    @property
    def source_error(self) -> Optional[str]:
        tx_error = self.tx_error
        rx_error = self.rx_error
        if tx_error and rx_error and tx_error != rx_error:
            return f"TX: {tx_error}; RX: {rx_error}"
        return tx_error or rx_error

    @property
    def source_diagnostics(self) -> dict:
        tx_source = self._tx_source
        rx_source = self._rx_source
        if tx_source is None:
            diagnostics = dict(getattr(rx_source, "diagnostics", {}) or {})
        elif rx_source is None or rx_source is tx_source:
            diagnostics = dict(getattr(tx_source, "diagnostics", {}) or {})
        else:
            diagnostics = self._merge_diagnostics(
                dict(getattr(tx_source, "diagnostics", {}) or {}),
                dict(getattr(rx_source, "diagnostics", {}) or {}))
        diagnostics["startup_retries"] = self._startup_retries
        diagnostics["startup_rf_state"] = self._startup_rf_state
        return diagnostics

    @staticmethod
    def _merge_diagnostics(tx: dict, rx: dict) -> dict:
        """Merge TX/RX endpoint diagnostics into one dict for the GUI.

        TX-side and RX-side keys are already namespaced (``tx_*`` /
        ``rx_*``), but device identity, counters and messages overlap, so
        those are combined explicitly.
        """
        merged = dict(tx)
        for key, value in rx.items():
            if key in ("counters", "messages", "last_message",
                       "mboard", "serial", "product", "channel"):
                continue
            merged.setdefault(key, value)
            if key.startswith("rx_"):
                merged[key] = value

        merged["mboard"] = tx.get("mboard")
        merged["serial"] = tx.get("serial")
        merged["product"] = tx.get("product")
        merged["tx_serial"] = tx.get("serial")
        merged["rx_serial"] = rx.get("serial")
        merged["tx_mboard"] = tx.get("mboard")
        merged["rx_mboard"] = rx.get("mboard")
        merged["tx_product"] = tx.get("product")
        merged["rx_product"] = rx.get("product")
        merged["link_mode"] = "two_device"

        tx_freq = tx.get("tx_freq")
        rx_freq = rx.get("rx_freq")
        if tx_freq is not None and rx_freq is not None:
            merged["freq_delta_hz"] = float(tx_freq) - float(rx_freq)

        counters = dict(tx.get("counters") or {})
        for key, value in (rx.get("counters") or {}).items():
            if key in counters:
                key = f"rx:{key}"
            counters[key] = value
        merged["counters"] = counters

        messages = list(tx.get("messages") or [])
        messages.extend(rx.get("messages") or [])
        merged["messages"] = messages[-8:]

        last_parts = []
        tx_last = tx.get("last_message")
        rx_last = rx.get("last_message")
        if tx_last:
            last_parts.append(f"TX: {tx_last}")
        if rx_last and rx_last != tx_last:
            last_parts.append(f"RX: {rx_last}")
        merged["last_message"] = " | ".join(last_parts)
        return merged

    def effective_report(self) -> dict:
        """Requested vs device-readback rates/gains for the GUI.

        The readback values are captured when UHD configures the device.
        ``None`` means the endpoint is absent or was never started, so the
        GUI must show "未回读" instead of pretending the request is in
        effect.  ``mismatches`` names the settings UHD silently changed
        (clamped gain, snapped sample rate).
        """
        diagnostics = self.source_diagnostics
        config = self.config
        tx_hw_requested = float(
            config.tx_hardware_rate or config.tx_sample_rate)
        report = {
            "running": self.running,
            "tx_active": bool(config.needs_tx),
            "rx_active": bool(config.needs_rx),
            "tx_rate_requested": tx_hw_requested,
            "rx_rate_requested": float(config.rx_sample_rate),
            "tx_dsp_rate": float(self.geometry.fs),
            "rx_dsp_rate": float(self.geometry.fs),
            "tx_rate": diagnostics.get("tx_rate"),
            "rx_rate": diagnostics.get("rx_rate"),
            "tx_resample_active": bool(
                diagnostics.get("tx_resample_active", False)),
            "tx_resample_ratio": diagnostics.get("tx_resample_ratio"),
            "tx_gain_requested": float(config.tx_gain),
            "rx_gain_requested": float(config.rx_gain),
            "tx_gain": diagnostics.get("tx_gain"),
            "rx_gain": diagnostics.get("rx_gain"),
        }
        report["readback"] = any(
            report[key] is not None
            for key in ("tx_rate", "rx_rate", "tx_gain", "rx_gain")
        )
        # TX stream health: distinguishes "device is silent because the
        # host never managed to send" from "device got the burst".
        counters = diagnostics.get("counters") or {}
        report["tx_samples_sent"] = diagnostics.get("tx_samples_sent")
        report["tx_last_send_age_s"] = diagnostics.get("tx_last_send_age_s")
        report["tx_send_stalls"] = int(counters.get("tx:send_stalled", 0))
        report["tx_burst_restarts"] = int(
            counters.get("tx:burst_restarted", 0))
        # Loopback startup RF-state check: "ok" (locked first open),
        # "retried" (bad X410 TX state cleared by a reopen), "no-signal"
        # (nothing radiated, nothing to repair) or "unconfirmed".
        report["startup_retries"] = self._startup_retries
        report["startup_rf_state"] = self._startup_rf_state
        mismatches = []
        # A snapped TX DAC rate is expected and compensated by the TX
        # resampler; only flag it when no conversion is in place.
        if (not report["tx_resample_active"]
                and rate_mismatch(
                    report["tx_rate_requested"], report["tx_rate"])):
            mismatches.append("TX 采样率")
        if rate_mismatch(
                report["rx_rate_requested"], report["rx_rate"]):
            mismatches.append("RX 采样率")
        if gain_mismatch(
                report["tx_gain_requested"], report["tx_gain"]):
            mismatches.append("TX 增益")
        if gain_mismatch(
                report["rx_gain_requested"], report["rx_gain"]):
            mismatches.append("RX 增益")
        report["mismatches"] = mismatches
        return report

    # -- gain control (RX gain sweep) ------------------------------------
    @property
    def gain_sweep_capability(self) -> dict:
        """Describe whether/how the current source can sweep RX gain."""
        source = self._rx_source
        return {
            "supported": bool(
                source is not None and getattr(
                    source, "gain_sweep_supported", False)),
        }

    def set_rx_gain(self, gain: float) -> Optional[float]:
        """Apply an RX gain now and return the device readback.

        The configuration is updated so a later status/JSON view shows the
        gain actually in effect.  The caller (the sweep runner) restores
        the original value when it finishes.
        """
        source = self._rx_source
        setter = getattr(source, "set_rx_gain", None)
        if not callable(setter):
            raise RuntimeError(
                "the current sample source has no RX gain control")
        actual = setter(float(gain))
        applied = float(actual if actual is not None else gain)
        new_config = replace(self.config, rx_gain=applied)
        new_config.__post_init__()
        self.config = new_config
        return actual

    def get_rx_gain(self) -> Optional[float]:
        getter = getattr(self._rx_source, "get_rx_gain", None)
        if not callable(getter):
            return None
        return getter()

    def get_tx_gain(self) -> Optional[float]:
        getter = getattr(self._tx_source, "get_tx_gain", None)
        if not callable(getter):
            return None
        return getter()

    def rx_gain_range(self) -> Optional[tuple]:
        getter = getattr(self._rx_source, "rx_gain_range", None)
        if not callable(getter):
            return None
        return getter()

    def device_info(self) -> dict:
        tx_source = self._tx_source
        rx_source = self._rx_source
        if tx_source is None:
            return {}
        if rx_source is None or rx_source is tx_source:
            getter = getattr(tx_source, "device_info", None)
            return dict(getter() or {}) if callable(getter) else {}

        info = {"link_mode": "two_device",
                "tx_device_args": self.config.effective_tx_device_args,
                "rx_device_args": self.config.effective_rx_device_args}
        tx_info = getattr(tx_source, "device_info", None)
        rx_info = getattr(rx_source, "device_info", None)
        tx_info = dict(tx_info() or {}) if callable(tx_info) else {}
        rx_info = dict(rx_info() or {}) if callable(rx_info) else {}
        info["tx"] = tx_info
        info["rx"] = rx_info
        for key, value in tx_info.items():
            info[f"tx_{key}"] = value
        for key, value in rx_info.items():
            info[f"rx_{key}"] = value
        return info

    def rx_level(self) -> dict:
        getter = getattr(self._rx_source, "rx_level", None)
        if not callable(getter):
            return {}
        return dict(getter() or {})

    def source_counters(self) -> dict:
        return dict(self.source_diagnostics.get("counters") or {})

    # -- loopback RF-state check -----------------------------------------
    def _loopback_rf_check_applies(self) -> bool:
        source = self._tx_source
        if (source is None
                or source is not self._rx_source
                or not self.config.needs_tx
                or not self.config.needs_rx
                or float(self.config.tx_gain) <= 0.0):
            return False
        # Imported late so a TX-only/RX-only build never needs the module.
        from ofdm_txrx.app.loopback import UhdLoopbackSource
        return isinstance(source, UhdLoopbackSource)

    def _pipeline_locked(self) -> bool:
        from ofdm_txrx.rx.processor import STATUS_LOCKED

        snapshot = self.process_latest()
        if snapshot.status != STATUS_LOCKED:
            return False
        ber = getattr(snapshot, "ber", None)
        return ber is None or float(ber) < 0.2

    def _tx_signal_present(self) -> bool:
        samples, _ = self.ring.latest_with_index(self.config.window_samples)
        ratio = guard_band_ratio_db(samples, float(self.geometry.fs))
        return ratio is not None and ratio <= STARTUP_SIGNAL_MARGIN_DB

    def _ensure_loopback_rf_state(self) -> None:
        """Detect and repair the X410's bad per-open TX state.

        A session that locks right after start is left alone; a session
        whose TX signal is present but never decodes is reopened once,
        which has cleared the state in every observed case.  Runs once
        per start session and never blocks longer than needed.
        """
        if self._startup_checked or not self._loopback_rf_check_applies():
            return
        self._startup_checked = True
        source = self._tx_source
        assert source is not None
        try:
            time.sleep(STARTUP_CHECK_SETTLE_S)
            for attempt in range(STARTUP_CHECK_ATTEMPTS):
                for _ in range(STARTUP_CHECK_WINDOWS):
                    if self._pipeline_locked():
                        self._startup_rf_state = (
                            "ok" if attempt == 0 else "retried")
                        return
                    time.sleep(STARTUP_CHECK_INTERVAL_S)
                if not self._tx_signal_present():
                    # Nothing is being radiated (TX below the noise floor
                    # or no loopback path); reopening would not help.
                    self._startup_rf_state = "no-signal"
                    return
                if attempt + 1 >= STARTUP_CHECK_ATTEMPTS:
                    self._startup_rf_state = "unconfirmed"
                    return
                source.stop()
                source.start()
                self._startup_retries += 1
                self.ring.clear()
                time.sleep(STARTUP_CHECK_SETTLE_S)
        finally:
            self.reset_stats()

    def start_source(self) -> None:
        """Start every endpoint required by the link mode (idempotent)."""
        self.ring.clear()
        tx_source = self._tx_source
        rx_source = self._rx_source
        started_tx = False
        if self.config.needs_tx and tx_source is not None:
            tx_source.start()
            started_tx = True
        if (self.config.needs_rx and rx_source is not None
                and rx_source is not tx_source):
            try:
                rx_source.start()
            except Exception:
                if started_tx:
                    try:
                        tx_source.stop()
                    except Exception:
                        pass
                raise
        self._running = True
        self._ensure_loopback_rf_state()

    def start_tx_source(self) -> None:
        """Start only the TX endpoint (used by the TX panel button)."""
        source = self._tx_source
        if not self.config.needs_tx or source is None:
            return
        source.start()
        self._running = True
        self._ensure_loopback_rf_state()

    def stop_tx_source(self) -> None:
        """Stop the TX endpoint.

        In loopback TX and RX share one handle, so this also stops the
        receive stream.
        """
        source = self._tx_source
        if source is not None:
            source.stop()
        self._reset_startup_check()
        # In two-device mode the RX endpoint may still be streaming.
        self._running = self.rx_running

    def start_rx_source(self) -> None:
        """Ensure the RX endpoint is streaming (used before DSP starts)."""
        source = self._rx_source
        if not self.config.needs_rx or source is None:
            return
        if not getattr(source, "running", False):
            source.start()
        if getattr(source, "running", False):
            self._running = True
        self._ensure_loopback_rf_state()

    def stop_rx_source(self, force: bool = False) -> None:
        """Stop the RX endpoint.

        A loopback handle also carries TX; stopping it here would silently
        kill the transmitter, so by default only the DSP worker is stopped
        in that case (``stop_tx_source`` stops the shared handle).

        ``force`` is for an RX-only session whose committed topology still
        shares the handle (e.g. the link mode was switched to 仅接收 but
        not applied yet): the acquisition must stop, so the shared handle
        -- and with it the transmitter -- is stopped too.
        """
        source = self._rx_source
        if source is None:
            return
        if source is self._tx_source:
            if force:
                self.stop_source()
            return
        source.stop()
        self._reset_startup_check()
        self._running = self.tx_running

    def stop_source(self) -> None:
        tx_source = self._tx_source
        rx_source = self._rx_source
        if tx_source is not None:
            try:
                tx_source.stop()
            finally:
                if rx_source is not None and rx_source is not tx_source:
                    rx_source.stop()
        elif rx_source is not None:
            rx_source.stop()
        self._running = False
        self._reset_startup_check()

    def process_latest(self) -> "RxSnapshot":
        if self.processor is None:
            raise RuntimeError(
                "process_latest() requires an RX link; this session is "
                "TX-only")
        from ofdm_txrx.rx.processor import STATUS_SEARCHING, RxSnapshot

        samples, abs_start = self.ring.latest_with_index(
            self.config.window_samples)
        if samples.size == 0:
            return RxSnapshot(
                timestamp=0.0,
                status=STATUS_SEARCHING,
                message="no samples yet",
                expected_config=self.sequence.pilot_config,
                nn_enabled=self._neural is not None,
                nn_model=self.neural_info,
            )
        worker = self._proc_worker
        if worker is not None:
            return worker.process(
                samples, abs_start=abs_start, mode=self.mode)
        return self.processor.process(
            samples, abs_start=abs_start, mode=self.mode)

    def reset_stats(self) -> None:
        if self._proc_worker is not None:
            self._proc_worker.reset_stats()
        if self.processor is not None:
            self.processor.reset_stats()

    # -- runtime reconfiguration ----------------------------------------
    def rebuild(self, **updates) -> TxSequence:
        """Apply configuration updates and recreate TX/RX state.

        The source is stopped before the ring is cleared, so no stale frame
        can leak into the new reference.
        """
        # Capture per-endpoint state before stopping: ``_running`` is not
        # reliable here because the GUI's start buttons historically only
        # started a source without updating it.
        was_tx_running = self.tx_running
        was_rx_running = self.rx_running
        self.stop_source()

        old_nn = (
            self.config.nn_enabled,
            self.config.nn_checkpoint,
            self.config.nn_provider,
        )
        new_config = replace(self.config, **updates)
        new_config.__post_init__()  # dataclasses.replace skips validation
        self.config = new_config
        self.geometry = new_config.geometry

        self.sequence = self._build_sequence()

        new_nn = (
            new_config.nn_enabled,
            new_config.nn_checkpoint,
            new_config.nn_provider,
        )
        if not new_config.nn_enabled or not new_config.needs_rx:
            previous = self._neural
            self._neural = None
            self._neural_error = None
            self._close_neural(previous)
        elif self._neural is None or new_nn != old_nn:
            previous = self._neural
            self._neural, self._neural_error = self._try_build_neural(
                provider=new_config.nn_provider)
            if self._neural is not previous:
                self._close_neural(previous)
        self.processor = self._build_processor()
        self._sync_proc_worker()
        self.ring.clear()
        tx_source, rx_source = self._build_sources()
        self._tx_source, self._rx_source = tx_source, rx_source

        # Restart every endpoint that was streaming before the rebuild.
        restarted = False
        try:
            if was_tx_running and tx_source is not None:
                tx_source.start()
                restarted = True
            if (was_rx_running and rx_source is not None
                    and rx_source is not tx_source):
                rx_source.start()
                restarted = True
        except Exception:
            # Do not leave a half-restarted link behind after a failed
            # reopen; the GUI reports the source error.
            if restarted and tx_source is not None:
                try:
                    tx_source.stop()
                except Exception:
                    pass
            self._running = False
            raise
        self._running = restarted
        if restarted:
            self._ensure_loopback_rf_state()
        return self.sequence

    # -- status ----------------------------------------------------------
    def reference_summary(self) -> dict:
        frame = self.sequence.build_frame(0)
        waveform = np.asarray(frame.waveform)
        rms = float(np.sqrt(np.mean(np.abs(waveform) ** 2)))
        peak = float(np.max(np.abs(waveform)))
        return {
            "modulation": self.sequence.modulation,
            "pilot_config": self.sequence.pilot_config,
            "pilot_seed": self.sequence.pilot_seed,
            "payload_seed": self.sequence.payload_seed,
            "frame_len": self.sequence.frame_len,
            "n_data_re": self.sequence.n_data_re,
            "bits_per_frame": frame.bits_per_frame,
            "sha256": frame.sha256,
            "tx_scale": self.sequence.tx_scale,
            "tx_peak": peak,
            "sync_header": self.sequence.sync_header,
            "header_len": self.sequence.header_len,
            "superframe_len": self.sequence.superframe_len,
            "tx_rms_dbfs": float(
                20.0 * math.log10(max(rms, 1e-12))),
            "running": self._running,
            "nn_enabled": self._neural is not None,
            "nn_provider": self.config.nn_provider,
            "nn_checkpoint": self.neural_info.get("checkpoint", ""),
            "nn_model": self.neural_info,
            "nn_error": self._neural_error or "",
        }

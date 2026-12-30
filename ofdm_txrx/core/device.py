"""UHD device plumbing shared by the TX/RX sources.

Holds the source interface, device discovery, diagnostics formatting and the
one-directional :class:`_UhdEndpoint` base class.  TX/RX subclasses live in
``ofdm_txrx.tx.sources`` / ``ofdm_txrx.rx.sources``; loopback lives in the
application layer because it drives both directions.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np

from ofdm_txrx.core.reference import TxSequence
from ofdm_txrx.core.resampler import StreamingResampler
from ofdm_txrx.core.ring_buffer import ComplexRingBuffer



def _enum_name(value: Any) -> str:
    """Best-effort name for a UHD enum value across binding versions."""
    name = getattr(value, "name", None)
    if isinstance(name, str):
        return name
    return str(value)


def _is_none_code(name: str) -> bool:
    return (
        name in ("0", "None", "none")
        or name.lower().endswith(".none")
    )


def _as_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _tune_fields(result: Any) -> Dict[str, float]:
    """Extract the usable fields of a UHD ``tune_result``."""
    if result is None:
        return {}
    fields = {}
    for source, target in (
        ("actual_rf_freq", "rf_freq"),
        ("actual_dsp_freq", "dsp_freq"),
        ("target_rf_freq", "target_rf_freq"),
        ("target_dsp_freq", "target_dsp_freq"),
    ):
        value = _as_float(getattr(result, source, None))
        if value is not None:
            fields[target] = value
    return fields


def _format_rate(value: Optional[float]) -> str:
    return "-" if value is None else f"{value / 1e6:.6f} Msps"


def _format_freq(value: Optional[float]) -> str:
    return "-" if value is None else f"{value / 1e9:.9f} GHz"


def _format_gain(value: Optional[float]) -> str:
    return "-" if value is None else f"{float(value):.1f} dB"


def rate_mismatch(
    requested: Optional[float], actual: Optional[float]
) -> bool:
    """Whether UHD applied a sample rate different from the request."""
    if requested is None or actual is None:
        return False
    return abs(float(actual) - float(requested)) > max(
        1.0, abs(float(requested)) * 1e-6)


def gain_mismatch(
    requested: Optional[float], actual: Optional[float],
    tolerance: float = 0.5,
) -> bool:
    """Whether UHD applied a gain different from the request.

    UHD clamps gains to the daughterboard range (e.g. many TX chains stop
    at 31.5 dB) and rounds to its step size, so a request can silently
    become a different value.
    """
    if requested is None or actual is None:
        return False
    return abs(float(actual) - float(requested)) > float(tolerance)


def _effective_rate_text(
    requested: Optional[float], actual: Optional[float]
) -> str:
    if actual is None:
        return "-"
    text = _format_rate(actual)
    if rate_mismatch(requested, actual):
        text += f" (请求 {_format_rate(requested)})"
    return text


def _effective_gain_text(
    requested: Optional[float], actual: Optional[float]
) -> str:
    if actual is None:
        return "-"
    text = _format_gain(actual)
    if gain_mismatch(requested, actual):
        text += f" (请求 {_format_gain(requested)})"
    return text


def _open_multi_usrp(uhd: Any, device_args: str, attempts: int = 3):
    """Open a ``MultiUSRP``, retrying briefly after a recent close.

    USB devices can stay claimed for a moment after their previous handle
    is dropped.  Retrying avoids the intermittent "device busy" failure
    seen when a rebuild reopens the device right after stopping it.
    """
    attempts = max(1, int(attempts))
    last_error: Optional[Exception] = None
    for attempt in range(attempts):
        try:
            return uhd.usrp.MultiUSRP(device_args or "")
        except Exception as exc:  # device may still be releasing
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.4 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _format_counters(counters: Dict[str, int]) -> str:
    interesting = {k: v for k, v in counters.items() if v}
    if not interesting:
        return "no stream errors"
    return ", ".join(
        f"{name}={count}" for name, count in sorted(interesting.items()))


def _meta_range_value(meta: Any, name: str) -> Optional[float]:
    """Read ``start()``/``stop()``/``step()`` from a UHD MetaRange."""
    value = getattr(meta, name, None)
    if callable(value):
        try:
            value = value()
        except Exception:
            return None
    return _as_float(value)


def meta_range_tuple(meta: Any) -> Optional[Tuple[float, float, float]]:
    """Convert a UHD gain MetaRange into ``(start, stop, step)``."""
    if meta is None:
        return None
    start = _meta_range_value(meta, "start")
    stop = _meta_range_value(meta, "stop")
    step = _meta_range_value(meta, "step")
    if start is None or stop is None:
        return None
    return (start, stop, step if step is not None else 0.0)


def _device_field(device: Any, key: str) -> str:
    """Read one field from a UHD ``device_addr_t``."""
    getter = getattr(device, "get", None)
    if callable(getter):
        for args in ((key, ""), (key,)):
            try:
                value = getter(*args)
            except Exception:
                continue
            if value:
                return str(value)
            break
    try:
        value = device[key]
    except Exception:
        return ""
    return "" if value is None else str(value)


def _device_args_text(device: Any) -> str:
    """Return UHD device args suitable for ``MultiUSRP``."""
    for name in ("to_string", "to_string_no_addr"):
        formatter = getattr(device, name, None)
        if callable(formatter):
            try:
                text = str(formatter()).strip()
            except Exception:
                continue
            if text:
                return text
    text = str(device).strip()
    # A Boost.Python repr is not usable as device args.
    if "object at 0x" in text or text.startswith("<"):
        return ""
    return text


def discover_uhd_devices() -> List[Dict[str, str]]:
    """Enumerate UHD devices visible on this host.

    Returns one dict per device with ``args`` (for ``--device-args``),
    ``label`` (for the GUI dropdown), ``serial``, ``product`` and ``type``.
    Raises ``RuntimeError`` when the UHD Python bindings cannot enumerate
    devices; callers should surface that message instead of crashing.
    """
    try:
        import uhd  # lazy dependency
    except Exception as exc:
        raise RuntimeError(
            f"UHD Python bindings unavailable: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        finder = getattr(uhd, "find_devices", None)
        if callable(finder):
            found = finder()
        else:
            # UHD 4.x Python bindings expose uhd.find(device_addr_t).
            find = getattr(uhd, "find", None)
            if not callable(find):
                raise AttributeError(
                    "the UHD Python bindings expose neither find_devices() "
                    "nor find()")
            addr_type = getattr(
                getattr(uhd, "types", None), "DeviceAddr", None)
            found = (
                find(addr_type("")) if callable(addr_type) else find(""))
    except Exception as exc:
        raise RuntimeError(
            f"UHD device discovery failed: {type(exc).__name__}: {exc}"
        ) from exc

    devices: List[Dict[str, str]] = []
    for device in found or ():
        args = _device_args_text(device)
        serial = _device_field(device, "serial")
        product = _device_field(device, "product")
        device_type = _device_field(device, "type")

        label_parts = []
        if product:
            label_parts.append(product)
        if device_type and device_type.lower() not in product.lower():
            label_parts.append(device_type)
        if serial:
            label_parts.append(f"serial={serial}")
        label = " ".join(label_parts) or args or "UHD device"
        devices.append({
            "args": args,
            "label": label,
            "serial": serial,
            "product": product,
            "type": device_type,
        })

    devices.sort(key=lambda item: (item["serial"], item["args"]))
    return devices


def format_source_diagnostics(diagnostics: Optional[Dict[str, Any]]) -> str:
    """One-line human-readable UHD diagnostic string for GUI/logs."""
    if not diagnostics:
        return ""

    parts = []
    tx_rate = diagnostics.get("tx_rate")
    rx_rate = diagnostics.get("rx_rate")
    if tx_rate is not None or rx_rate is not None:
        parts.append(
            "TX rate "
            f"{_effective_rate_text(diagnostics.get('tx_rate_requested'), tx_rate)}"
            " / RX rate "
            f"{_effective_rate_text(diagnostics.get('rx_rate_requested'), rx_rate)}")

    tx_gain = diagnostics.get("tx_gain")
    rx_gain = diagnostics.get("rx_gain")
    if tx_gain is not None or rx_gain is not None:
        parts.append(
            "TX gain "
            f"{_effective_gain_text(diagnostics.get('tx_gain_requested'), tx_gain)}"
            " / RX gain "
            f"{_effective_gain_text(diagnostics.get('rx_gain_requested'), rx_gain)}")

    tx_freq = diagnostics.get("tx_freq")
    rx_freq = diagnostics.get("rx_freq")
    delta = diagnostics.get("freq_delta_hz")
    if tx_freq is not None or rx_freq is not None:
        freq_text = (
            f"TX freq {_format_freq(tx_freq)} / "
            f"RX freq {_format_freq(rx_freq)}")
        if delta is not None:
            freq_text += f" (Δ {delta:+.1f} Hz)"
        parts.append(freq_text)

    rms_dbfs = diagnostics.get("rx_rms_dbfs")
    if rms_dbfs is not None:
        level = f"RX level {float(rms_dbfs):.1f} dBFS"
        peak = diagnostics.get("rx_peak")
        if peak is not None:
            level += f" (peak {float(peak):.3f}"
            clip = diagnostics.get("rx_clip_fraction")
            if clip is not None:
                level += f", clip {float(clip):.2%}"
            level += ")"
        parts.append(level)

    limit = diagnostics.get("cfo_limit_hz")
    if limit is not None:
        parts.append(f"CP CFO limit ±{float(limit):.1f} Hz")

    counters = diagnostics.get("counters") or {}
    parts.append(_format_counters(counters))

    last_message = diagnostics.get("last_message")
    if last_message:
        parts.append(str(last_message))
    return "UHD: " + " | ".join(parts)


def _add_tx_age(result: Dict[str, Any]) -> None:
    """Expose how long the TX thread has gone without a send.

    A growing age while TX is supposed to run means the host-side streamer
    is stuck (queue full / device not draining), which looks identical to
    "no signal" at the receiver but has a very different fix from a lost
    burst.
    """
    last = result.get("tx_last_send_mono")
    if last is not None:
        result["tx_last_send_age_s"] = max(
            0.0, time.monotonic() - float(last))


class SampleSource:
    """Common source interface used by :class:`controller.Controller`."""

    def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def stop(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def set_sequence(self, sequence: TxSequence) -> None:  # pragma: no cover
        raise NotImplementedError

    @property
    def running(self) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    # -- gain control (used by the RX gain sweep) ------------------------
    @property
    def gain_sweep_supported(self) -> bool:
        """Whether ``set_rx_gain`` changes the physical receive gain."""
        return False

    def set_rx_gain(self, gain: float) -> Optional[float]:  # pragma: no cover
        raise NotImplementedError

    def get_rx_gain(self) -> Optional[float]:  # pragma: no cover
        raise NotImplementedError

    def get_tx_gain(self) -> Optional[float]:  # pragma: no cover
        raise NotImplementedError

    def rx_gain_range(self) -> Optional[Tuple[float, float, float]]:
        return None

    def device_info(self) -> Dict[str, Any]:
        return {}

    def rx_level(self) -> Dict[str, Any]:
        return {}


class _UhdEndpoint(SampleSource):
    """Shared plumbing for one-directional USRP sources.

    Unlike :class:`UhdLoopbackSource` (one shared ``MultiUSRP`` handle for
    both directions), a :class:`UhdTxSource` / :class:`UhdRxSource` pair
    opens two independent handles, one per physical device.
    """

    role = "endpoint"

    def __init__(
        self,
        sample_rate: float,
        device_args: str = "",
        freq: float = 5.8e9,
        bandwidth: float = 0.0,
        tx_gain: float = 60.0,
        rx_gain: float = 30.0,
        tx_antenna: str = "TX/RX",
        rx_antenna: str = "RX2",
        channel: int = 0,
        block_frames: int = 50,
        tx_settle_s: float = 0.0,
        rx_block_samples: int = 65536,
        n_fft: int = 512,
        dsp_sample_rate: Optional[float] = None,
        tx_lo_offset: float = 0.0,
    ) -> None:
        self.sample_rate = float(sample_rate)
        self.dsp_sample_rate = float(
            dsp_sample_rate if dsp_sample_rate else self.sample_rate)
        self.device_args = device_args
        self.freq = float(freq)
        self.tx_lo_offset = float(tx_lo_offset)
        # The RF bandwidth covers the target-rate OFDM signal; do not widen
        # it to a snapped hardware rate.
        self.bandwidth = float(bandwidth) if bandwidth > 0 else self.dsp_sample_rate
        self.tx_gain = float(tx_gain)
        self.rx_gain = float(rx_gain)
        self.tx_antenna = tx_antenna
        self.rx_antenna = rx_antenna
        self.channel = int(channel)
        self.block_frames = int(block_frames)
        self.tx_settle_s = float(tx_settle_s)
        self.rx_block_samples = int(rx_block_samples)
        self.n_fft = int(n_fft)

        self._diag_lock = threading.Lock()
        self._gain_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._uhd = None
        self._usrp = None
        self._streamer = None
        self._error: Optional[str] = None

        self._diagnostics: Dict[str, Any] = {"source": "uhd", "role": self.role}
        self._counters: Dict[str, int] = {}
        self._messages: Deque[str] = deque(maxlen=8)
        self._rx_level_samples = 0
        self._rx_level_power = 0.0
        self._rx_level_peak = 0.0
        self._rx_level_clipped = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def error(self) -> Optional[str]:
        return self._error

    @property
    def diagnostics(self) -> Dict[str, Any]:
        with self._diag_lock:
            result = dict(self._diagnostics)
            result["counters"] = dict(self._counters)
            result["messages"] = list(self._messages)
        _add_tx_age(result)
        return result

    def _add_tx_samples(self, count: int) -> None:
        """Track accepted TX samples and the age of the last send."""
        with self._diag_lock:
            self._diagnostics["tx_samples_sent"] = (
                int(self._diagnostics.get("tx_samples_sent", 0))
                + int(count))
            self._diagnostics["tx_last_send_mono"] = time.monotonic()

    def set_sequence(self, sequence: TxSequence) -> None:
        """No-op for receive-only sources."""

    def _record_message(self, message: str, level: str = "info") -> None:
        with self._diag_lock:
            self._messages.append(message)
            self._diagnostics["last_message"] = message

    def _record_event(
        self, key: str, message: str, level: str = "warning"
    ) -> None:
        with self._diag_lock:
            count = self._counters.get(key, 0) + 1
            self._counters[key] = count
            text = f"{message} (x{count})"
            self._diagnostics["last_message"] = text
            if count == 1 or count % 100 == 0:
                self._messages.append(text)

    @staticmethod
    def _safe_query(getter, *args):
        try:
            return getter(*args)
        except TypeError:
            try:
                return getter()
            except Exception:
                return None
        except Exception:
            return None

    @classmethod
    def _query(cls, obj, name: str, *args):
        getter = getattr(obj, name, None)
        if not callable(getter):
            return None
        return cls._safe_query(getter, *args)

    def _open_device(self) -> None:
        import uhd  # lazy dependency

        self._release_device()
        self._uhd = uhd
        self._usrp = _open_multi_usrp(uhd, self.device_args)
        for setter in (
            lambda: self._usrp.set_clock_source("internal"),
            lambda: self._usrp.set_time_source("internal"),
        ):
            try:
                setter()
            except Exception:
                pass

    def _make_stream_args(self):
        stream_args = self._uhd.usrp.StreamArgs("fc32", "sc16")
        stream_args.channels = [self.channel]
        # Smaller packets (see UhdLoopbackSource) keep the X410 ingress
        # from dropping packets; default 512, override with OFDM_UHD_SPP.
        spp = os.environ.get("OFDM_UHD_SPP", "512")
        if spp:
            stream_args.args["spp"] = str(spp)
        return stream_args

    def _collect_endpoint_diagnostics(self, tune=None) -> None:
        """Read back the rates/frequencies actually used by this endpoint."""
        usrp = self._usrp
        if usrp is None:
            return

        is_tx = self.role == "tx"
        prefix = "tx" if is_tx else "rx"
        getter = "get_" + prefix
        rate = _as_float(self._query(
            usrp, getter + "_rate", self.channel))
        freq = _as_float(self._query(
            usrp, getter + "_freq", self.channel))
        gain = _as_float(self._query(
            usrp, getter + "_gain", self.channel))
        antenna = self._query(usrp, getter + "_antenna", self.channel)
        tune_fields = _tune_fields(tune)

        usrp_info = self._query(usrp, "get_usrp_info")
        if usrp_info is None:
            usrp_info = self._query(
                usrp, "get_usrp_tx_info" if is_tx else "get_usrp_rx_info",
                self.channel)
        serial = None
        product = None
        if usrp_info is not None:
            for key in ("serial", "mboard_serial", "module_serial"):
                serial = _device_field(usrp_info, key) or serial
                if serial:
                    break
            for key in ("product", "mboard_id", "mboard_name"):
                product = _device_field(usrp_info, key) or product
                if product:
                    break

        info: Dict[str, Any] = {
            "source": "uhd",
            "role": self.role,
            "device_args": self.device_args,
            "channel": self.channel,
            f"{prefix}_rate_requested": self.sample_rate,
            f"{prefix}_rate": rate,
            f"{prefix}_dsp_rate": self.dsp_sample_rate,
            f"{prefix}_freq_requested": self.freq,
            f"{prefix}_lo_offset_requested": (
                self.tx_lo_offset if is_tx else 0.0),
            f"{prefix}_freq": freq,
            f"{prefix}_rf_freq": tune_fields.get("rf_freq"),
            f"{prefix}_dsp_freq": tune_fields.get("dsp_freq"),
            f"{prefix}_gain": gain,
            f"{prefix}_gain_requested": (
                self.tx_gain if is_tx else self.rx_gain),
            f"{prefix}_antenna": antenna,
            f"{prefix}_subdev": self._query(
                usrp, "get_tx_subdev_name" if is_tx else "get_rx_subdev_name",
                self.channel),
            "mboard": self._query(usrp, "get_mboard_name"),
            "serial": serial,
            "product": product,
            "master_clock_rate": _as_float(self._query(
                usrp, "get_master_clock_rate")),
            "num_mboards": self._query(usrp, "get_num_mboards"),
            "clock_source": self._query(
                usrp, "get_clock_source", 0),
            "time_source": self._query(
                usrp, "get_time_source", 0),
            "cfo_limit_hz": (
                self.dsp_sample_rate / (2.0 * max(1, self.n_fft))),
            "cpu_format": "fc32",
            "otw_format": "sc16",
        }
        with self._diag_lock:
            self._diagnostics.update(info)

        requested_gain = self.tx_gain if is_tx else self.rx_gain
        if rate_mismatch(self.sample_rate, rate):
            self._record_event(
                f"{prefix}_rate_mismatch",
                f"{prefix.upper()} sample rate: requested "
                f"{_format_rate(self.sample_rate)}, device applied "
                f"{_format_rate(rate)}")
        if gain_mismatch(requested_gain, gain):
            self._record_event(
                f"{prefix}_gain_mismatch",
                f"{prefix.upper()} gain: requested "
                f"{_format_gain(requested_gain)}, device applied "
                f"{_format_gain(gain)}")

        label = "UHD TX" if is_tx else "UHD RX"
        self._record_message(
            "{}: requested rate={:.6f} Msps, actual={}; "
            "requested freq={:.9f} GHz, actual={} "
            "(rf={}, dsp={})".format(
                label,
                self.sample_rate / 1e6,
                _format_rate(rate),
                self.freq / 1e9,
                _format_freq(freq),
                _format_freq(tune_fields.get("rf_freq")),
                _format_freq(tune_fields.get("dsp_freq")),
            ))
        self._record_message(
            "{} device: args='{}', mboard={}, serial={}, {}, "
            "gain={}, antenna={}, stream=fc32/sc16".format(
                label, self.device_args or "<first>", info["mboard"],
                serial, prefix.upper() + " subdev="
                + str(info.get(f"{prefix}_subdev")),
                gain, antenna))

    def _publish_resampler(
        self, prefix: str, resampler: Optional[StreamingResampler]
    ) -> None:
        """Expose the stream-conversion state to the GUI/diagnostics."""
        with self._diag_lock:
            self._diagnostics[f"{prefix}_resample_active"] = bool(
                resampler is not None and resampler.active)
            self._diagnostics[f"{prefix}_resample_ratio"] = (
                None if resampler is None else float(resampler.ratio))

    def _accumulate_rx_level(self, samples: np.ndarray) -> None:
        if samples.size == 0:
            return
        magnitude = np.abs(samples)
        self._rx_level_samples += int(samples.size)
        self._rx_level_power += float(np.sum(magnitude * magnitude))
        self._rx_level_peak = max(
            self._rx_level_peak, float(magnitude.max()))
        self._rx_level_clipped += int(
            np.count_nonzero(magnitude >= 0.99))

        if self._rx_level_samples < max(1, int(self.sample_rate)):
            return

        rms = np.sqrt(
            self._rx_level_power / max(1, self._rx_level_samples))
        rms_dbfs = float(20.0 * np.log10(max(rms, 1e-12)))
        clip_fraction = self._rx_level_clipped / self._rx_level_samples
        peak = self._rx_level_peak
        self._rx_level_samples = 0
        self._rx_level_power = 0.0
        self._rx_level_peak = 0.0
        self._rx_level_clipped = 0

        with self._diag_lock:
            self._diagnostics["rx_rms_dbfs"] = rms_dbfs
            self._diagnostics["rx_peak"] = peak
            self._diagnostics["rx_clip_fraction"] = clip_fraction

        if rms_dbfs < -60.0:
            self._record_event(
                "rx:low_level",
                f"RX level is very low ({rms_dbfs:.1f} dBFS, "
                f"peak={peak:.3f}); check TX/RX ports, cable and gains")
        elif peak >= 0.99 or clip_fraction > 1e-4:
            self._record_event(
                "rx:clipping",
                f"RX may be saturating (peak={peak:.3f}, "
                f"clipped={clip_fraction:.2%}, rms={rms_dbfs:.1f} dBFS); "
                "increase attenuation or lower TX/RX gain")

    def _inspect_rx_metadata(self, metadata, received: int) -> None:
        code_name = _enum_name(getattr(metadata, "error_code", None))
        if not _is_none_code(code_name):
            if not (code_name.lower().endswith("timeout") and received == 0):
                detail = ""
                try:
                    detail = str(metadata.strerror())
                except Exception:
                    pass
                self._record_event(
                    f"rx:{code_name}",
                    f"RX metadata error '{code_name}'"
                    + (f": {detail}" if detail else ""))

        if bool(getattr(metadata, "out_of_sequence", False)):
            self._record_event(
                "rx:out_of_sequence",
                "RX stream is out of sequence: samples were dropped "
                "between receive buffers")

    def _inspect_tx_async(self, async_metadata) -> bool:
        """Count a TX async event; return True if the burst was lost."""
        code_name = _enum_name(getattr(async_metadata, "event_code", None))
        lower = code_name.lower()
        if "underflow" in lower:
            self._record_event(
                "tx:underflow",
                "TX underflow detected: host did not supply samples "
                "fast enough; transmitted stream has a gap")
            return True
        if "seq_error" in lower:
            self._record_event(
                f"tx:{code_name}",
                f"TX async event '{code_name}' detected")
            return False
        if "time_error" in lower:
            self._record_event(
                f"tx:{code_name}",
                f"TX async event '{code_name}' detected")
            return True
        return False

    def _drain_tx_async(self) -> bool:
        """Drain pending TX async events; True if a burst must be re-armed."""
        if self._streamer is None or self._uhd is None:
            return False
        reconnect = False
        try:
            async_metadata = self._uhd.types.TXAsyncMetadata()
            while self._streamer.recv_async_msg(async_metadata, 0.0):
                reconnect = (
                    self._inspect_tx_async(async_metadata) or reconnect)
        except Exception:
            pass
        return reconnect

    def _release_device(self) -> None:
        self._streamer = None
        self._usrp = None

    def device_info(self) -> Dict[str, Any]:
        diagnostics = self.diagnostics
        info = {
            "source": "uhd",
            "role": self.role,
            "device_args": self.device_args,
            "mboard": diagnostics.get("mboard"),
            "serial": diagnostics.get("serial"),
            "product": diagnostics.get("product"),
            "channel": self.channel,
        }
        if self.role == "tx":
            info.update({
                "tx_antenna": diagnostics.get("tx_antenna"),
                "tx_rate": diagnostics.get("tx_rate"),
                "tx_freq": diagnostics.get("tx_freq"),
                "tx_gain": diagnostics.get("tx_gain"),
            })
        else:
            info.update({
                "rx_antenna": diagnostics.get("rx_antenna"),
                "rx_rate": diagnostics.get("rx_rate"),
                "rx_freq": diagnostics.get("rx_freq"),
                "rx_gain": diagnostics.get("rx_gain"),
            })
        return info

    def rx_level(self) -> Dict[str, Any]:
        diagnostics = self.diagnostics
        return {
            "rms_dbfs": diagnostics.get("rx_rms_dbfs"),
            "peak": diagnostics.get("rx_peak"),
            "clip_fraction": diagnostics.get("rx_clip_fraction"),
        }



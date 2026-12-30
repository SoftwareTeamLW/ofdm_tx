"""Command-line parsing for the OFDM application.

``AppConfig`` (the validated runtime configuration) lives in
:mod:`ofdm_txrx.core.config`; it is re-exported here for existing imports.
"""

from __future__ import annotations

import argparse
from typing import List, Optional

from ofdm_txrx._profile import LINK_MODES
from ofdm_txrx.core.config import AppConfig, device_identity
from ofdm_txrx.core.const import NN_PROVIDER_CHOICES
from ofdm_txrx.core.dsp_utils import MODULATION_CONFIG, PILOT_CONFIGS

__all__ = ["AppConfig", "device_identity", "build_parser",
           "config_from_args", "parse_args"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="OFDM self-transmit / self-receive receiver "
                    "(DeepRx numerology + DeepRx synchroniser)"
    )
    parser.add_argument("--no-gui", action="store_true",
                        help="run the headless loopback benchmark")
    parser.add_argument("--modulation", choices=tuple(MODULATION_CONFIG),
                        default="16QAM",
                        help="TX data modulation")
    parser.add_argument("--pilot-config", choices=tuple(PILOT_CONFIGS),
                        default="2_pilots_A",
                        help="TX pilot pattern")
    parser.add_argument("--pilot-seed", type=int, default=0,
                        help="deterministic pilot seed shared by TX and RX")
    parser.add_argument("--payload-seed", type=int, default=42,
                        help="reference payload seed")
    parser.add_argument("--tx-scale", type=float, default=0.7,
                        help="TX peak after DC removal, in (0, 1] "
                             "(default: 0.7, same as the reference project)")
    parser.add_argument("--k-frames", type=int, default=5,
                        help="frames used by the pilot detector")
    parser.add_argument("--window-frames", type=int, default=10,
                        help="acquisition window length in frames")
    parser.add_argument("--process-hz", type=float, default=5.0,
                        help="headless/GUI processing rate")
    parser.add_argument("--windows", type=int, default=20,
                        help="number of processing windows in --no-gui mode")
    parser.add_argument("--strict", action="store_true",
                        help="exit non-zero when the final window is not locked")
    parser.add_argument("--json-output", default=None,
                        help="write headless results to a JSON file")

    sync_header = parser.add_argument_group(
        "scheme B sync header (independent-device acquisition)")
    sync_header.add_argument(
        "--sync-header", action="store_true",
        help="insert a superframe sync header before every payload period "
             "and acquire on it instead of the cross-frame pilots")
    sync_header.add_argument(
        "--sync-header-seed", type=int, default=0,
        help="deterministic sync-header seed shared by TX and RX")
    sync_header.add_argument(
        "--header-metric-threshold", type=float, default=0.25,
        help="normalised header correlation floor (default: 0.25)")
    sync_header.add_argument(
        "--header-valid-ratio", type=float, default=0.4,
        help="fraction of measured headers' data frames that must decode "
             "for 'locked' (default: 0.4)")
    sync_header.add_argument(
        "--header-measure-frames", type=int, default=4,
        help="data frames scored around each header (default: 4)")

    nn = parser.add_argument_group("DeepRx neural receiver")
    nn.add_argument("--nn", dest="nn", action="store_true", default=True,
                    help="enable the DeepRx receiver alongside LMMSE "
                         "(default)")
    nn.add_argument("--no-nn", dest="nn", action="store_false",
                    help="disable DeepRx and run the traditional receiver "
                         "only")
    nn.add_argument("--nn-checkpoint", default="",
                    help="DeepRx .onnx checkpoint (cpu/cuda) or .engine "
                         "(tensorrt); empty -> checkpoints/"
                         "deeprx_publication/best_model.{onnx,engine}")
    nn.add_argument("--nn-provider", choices=NN_PROVIDER_CHOICES,
                    default="cuda",
                    help="cpu/cuda load .onnx via ONNX Runtime; tensorrt "
                         "loads the prebuilt .engine directly")
    nn.add_argument("--nn-warmup", type=int, default=1,
                    help="warm-up inferences before timing (default: 1)")

    uhd = parser.add_argument_group("UHD")
    uhd.add_argument(
        "--link-mode", choices=LINK_MODES, default="loopback",
        help="loopback: one device TX+RX; two_device: separate TX/RX "
             "devices; tx_only / rx_only: one side only")
    uhd.add_argument(
        "--device-args", default="",
        help='fallback/loopback UHD device args, e.g. "serial=2508159"')
    uhd.add_argument(
        "--tx-device-args", default="",
        help='TX device args for two_device/tx_only, e.g. "serial=A"')
    uhd.add_argument(
        "--rx-device-args", default="",
        help='RX device args for two_device/rx_only, e.g. "serial=B"')
    uhd.add_argument("--freq", type=float, default=5.8e9)
    uhd.add_argument("--bandwidth", type=float, default=0.0,
                     help="RF bandwidth (0 -> sample rate)")
    uhd.add_argument(
        "--tx-sample-rate", type=float, default=0.0,
        help="TX target/DSP sample rate in Hz (0 -> geometry default); "
             "defines the air-interface timing and must match "
             "--rx-sample-rate")
    uhd.add_argument(
        "--tx-hardware-rate", type=float, default=0.0,
        help="actual TX DAC rate in Hz (0 -> --tx-sample-rate); when it "
             "differs from the target rate the TX waveform is resampled "
             "to the rate UHD applies")
    uhd.add_argument(
        "--rx-sample-rate", type=float, default=0.0,
        help="RX target/DSP sample rate in Hz (0 -> geometry default); "
             "also drives the synchroniser's Hz conversions")
    uhd.add_argument(
        "--tx-lo-offset", type=float, default=0.0,
        help="diagnostic TX LO offset in Hz: tune the frontend/LO to "
             "--freq + offset and the DSP/NCO to -offset so the carrier "
             "stays at --freq (needs a TX hardware rate large enough for "
             "the offset and --bandwidth wide enough to pass it)")
    uhd.add_argument("--tx-gain", type=float, default=60.0)
    uhd.add_argument("--rx-gain", type=float, default=30.0)
    uhd.add_argument("--tx-antenna", default="TX/RX")
    uhd.add_argument("--rx-antenna", default="RX2")
    uhd.add_argument("--channel", type=int, default=0)
    uhd.add_argument("--uhd-block-frames", type=int, default=50)
    uhd.add_argument("--tx-settle-s", type=float, default=2.0,
                     help="quiet lead-in seconds before TX payload (0 = off)")

    sweep = parser.add_argument_group("RX gain sweep (headless)")
    sweep.add_argument(
        "--rx-gain-sweep", default="",
        help="sweep RX gain: start:end:step (e.g. 10:50:10) or "
             "comma-separated dB values; modulation, pilot style, pilot "
             "seed, payload seed and TX gain stay fixed")
    sweep.add_argument(
        "--sweep-settle", type=float, default=0.5,
        help="seconds to wait after each RX gain change (default: 0.5)")
    sweep.add_argument(
        "--sweep-warmup", type=float, default=1.0,
        help="seconds of discarded warm-up per point (default: 1.0)")
    sweep.add_argument(
        "--sweep-dwell", type=float, default=10.0,
        help="seconds of measured data per point in time mode "
             "(default: 10.0)")
    sweep.add_argument(
        "--sweep-windows", type=int, default=0,
        help="fixed number of distinct measured windows per point; "
             "0 = time mode using --sweep-dwell")
    sweep.add_argument(
        "--sweep-windows-timeout", type=float, default=0.0,
        help="maximum seconds per point in fixed-window mode; "
             "0 = automatic (5x nominal + 10 s)")
    sweep.add_argument(
        "--sweep-output", default="",
        help="output base path (default: "
             "~/ofdm_tx_rx_gain_sweep/sweep_<timestamp>)")
    sweep.add_argument(
        "--no-sweep-plot", action="store_true",
        help="skip the PNG line charts")
    return parser


def config_from_args(args: argparse.Namespace) -> AppConfig:
    return AppConfig(
        modulation=args.modulation,
        pilot_config=args.pilot_config,
        pilot_seed=args.pilot_seed,
        payload_seed=args.payload_seed,
        tx_scale=args.tx_scale,
        k_frames=args.k_frames,
        process_window_frames=args.window_frames,
        process_hz=args.process_hz,
        sync_header=args.sync_header,
        sync_header_seed=args.sync_header_seed,
        header_metric_threshold=args.header_metric_threshold,
        header_valid_ratio_threshold=args.header_valid_ratio,
        header_measure_frames=args.header_measure_frames,
        nn_enabled=args.nn,
        nn_checkpoint=args.nn_checkpoint,
        nn_provider=args.nn_provider,
        nn_warmup=args.nn_warmup,
        link_mode=args.link_mode,
        device_args=args.device_args,
        tx_device_args=args.tx_device_args,
        rx_device_args=args.rx_device_args,
        freq=args.freq,
        bandwidth=args.bandwidth,
        tx_sample_rate=args.tx_sample_rate,
        tx_hardware_rate=args.tx_hardware_rate,
        tx_lo_offset=args.tx_lo_offset,
        rx_sample_rate=args.rx_sample_rate,
        tx_gain=args.tx_gain,
        rx_gain=args.rx_gain,
        tx_antenna=args.tx_antenna,
        rx_antenna=args.rx_antenna,
        channel=args.channel,
        uhd_block_frames=args.uhd_block_frames,
        tx_settle_s=args.tx_settle_s,
        windows=args.windows,
        strict=args.strict,
        json_output=args.json_output,
        rx_gain_sweep=args.rx_gain_sweep,
        sweep_settle_s=args.sweep_settle,
        sweep_warmup_s=args.sweep_warmup,
        sweep_dwell_s=args.sweep_dwell,
        sweep_windows=args.sweep_windows,
        sweep_windows_timeout_s=args.sweep_windows_timeout,
        sweep_output=args.sweep_output,
        sweep_plot=not args.no_sweep_plot,
    )


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)

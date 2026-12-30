#!/usr/bin/env python3
"""OFDM self-transmit / self-receive receiver.

Examples
--------
GUI::

    python3 app.py

Headless USRP loopback (one shared device, TX/RX -> attenuator -> RX2).
The DeepRx/LMMSE comparison is enabled by default; add ``--no-nn`` for the
traditional receiver only::

    python3 app.py --no-gui --device-args "serial=..." --freq 5.8e9 \
        --modulation 64QAM --pilot-config 2_pilots_A --windows 20

RX gain sweep (TX gain, modulation, pilot style/seeds fixed)::

    python3 app.py --rx-gain-sweep 10:50:10 --device-args "serial=..." \
        --sweep-settle 1 --sweep-warmup 2 --sweep-dwell 10
"""

from __future__ import annotations

import json
import sys
import time
from typing import TYPE_CHECKING, List, Optional

from ofdm_txrx.app.config import AppConfig, config_from_args, parse_args
from ofdm_txrx.app.controller import Controller
from ofdm_txrx.core.device import format_source_diagnostics

if TYPE_CHECKING:  # The TX-only build must not import the RX chain.
    from ofdm_txrx.rx.processor import RxSnapshot


def _fmt_ms(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:.2f}"


def _format_snapshot(snap: RxSnapshot) -> str:
    detected = snap.detected_config or "-"
    evm = "-" if snap.evm_db is None else f"{snap.evm_db:7.1f} dB"
    line = (
        f"[{snap.status:9s}] idx={snap.frame_index:6d} "
        f"detect={detected:11s} cfo={snap.cfo_hz:9.1f} Hz "
        f"conf={snap.confidence:5.3f} valid={snap.valid_ratio:4.2f} "
        f"BER(win)={snap.ber_window:.6f} BER(all)={snap.ber:.6f} "
        f"EVM={evm}"
    )
    if snap.nn_enabled:
        if snap.nn_error:
            line += f" | NN=ERR({snap.nn_error[:80]})"
        else:
            nn_all = (
                "-" if snap.nn_ber is None else f"{snap.nn_ber:.6f}")
            nn_win = (
                "-" if snap.nn_ber_window is None
                else f"{snap.nn_ber_window:.6f}")
            line += f" | NN_BER(win)={nn_win} NN_BER(all)={nn_all}"
        line += (
            f" | t_conv={_fmt_ms(snap.conv_time_ms)}ms"
            f" t_nn={_fmt_ms(snap.nn_time_ms)}ms")
    return line


def run_tx_headless(config: AppConfig) -> int:
    """Transmit until Ctrl+C (``--no-gui`` with ``tx_only``).

    No RX chain is built; the loop only watches the source error and prints
    the device readback (actual DAC rate, gains) every few seconds, which is
    the primary clue to "did my rate change apply?".
    """
    if config.needs_rx:
        print(
            "TX headless mode needs link_mode='tx_only'",
            file=sys.stderr)
        return 2
    controller = Controller(config)
    print(
        "reference:",
        f"{config.modulation}/{config.pilot_config}",
        f"frame_len={controller.sequence.frame_len}",
        f"fs={config.tx_sample_rate:g}",
        f"dac={config.tx_hardware_rate:g}",
    )
    try:
        controller.start_tx_source()
    except Exception as exc:
        print(f"UHD start failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 2
    report = format_source_diagnostics(controller.source_diagnostics)
    if report:
        print(report)
    print("TX running; press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(5.0)
            error = controller.source_error
            if error:
                print(f"TX error: {error}", file=sys.stderr)
                return 1
            report = format_source_diagnostics(controller.source_diagnostics)
            if report:
                print(report)
    except KeyboardInterrupt:
        return 0
    finally:
        controller.stop_source()


def run_headless(config: AppConfig) -> int:
    if not config.needs_rx:
        print(
            "--no-gui needs an RX side; link_mode='tx_only' has nothing to "
            "process",
            file=sys.stderr)
        return 2
    controller = Controller(config)
    snapshots: List[RxSnapshot] = []

    if config.nn_enabled:
        if controller.neural is None:
            print(
                "neural receiver unavailable: "
                f"{controller.neural_error}; use --no-nn to run the "
                "traditional receiver only",
                file=sys.stderr)
            return 2
        info = controller.neural_info
        artifact = info.get("engine") or info.get("checkpoint", "")
        artifact_label = "engine" if info.get("engine") else "checkpoint"
        print(
            "neural:",
            f"provider={info.get('provider_request', config.nn_provider)}",
            f"actual={','.join(info.get('providers', [])) or '-'}",
            f"{artifact_label}={artifact}",
            f"warmup={info.get('warmup_runs', 0)}",
        )
        if info.get("load_warning"):
            print(f"neural warning: {info['load_warning']}", file=sys.stderr)

    print(
        "reference:",
        f"{config.modulation}/{config.pilot_config}",
        f"frame_len={controller.sequence.frame_len}",
        f"data_re={controller.sequence.n_data_re}",
        f"neural={'on' if controller.neural is not None else 'off'}",
    )
    try:
        controller.start_source()
    except Exception as exc:
        print(f"UHD start failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 2
    # Print the device readback, not just the requested config: UHD may
    # clamp gains or snap sample rates.
    device_report = format_source_diagnostics(controller.source_diagnostics)
    if device_report:
        print(device_report)
    try:
        period = 1.0 / config.process_hz
        deadline = time.monotonic() + max(
            5.0, config.windows * period + 3.0)
        while len(snapshots) < config.windows:
            if time.monotonic() > deadline:
                break
            time.sleep(period)
            if controller.source_error:
                print(f"source error: {controller.source_error}",
                      file=sys.stderr)
                break
            if controller.ring.size < config.min_acquisition_samples:
                continue
            snapshot = controller.process_latest()
            snapshots.append(snapshot)
            print(_format_snapshot(snapshot))
    finally:
        controller.stop_source()

    if config.json_output:
        with open(config.json_output, "w", encoding="utf-8") as handle:
            json.dump(
                [s.to_dict() for s in snapshots],
                handle, ensure_ascii=False, indent=2)
        print(f"wrote {config.json_output}")

    if not snapshots:
        print("no processing window completed", file=sys.stderr)
        return 1

    last = snapshots[-1]
    locked_windows = sum(
        1 for s in snapshots
        if s.status == "locked" and s.detected_ok is not False)
    nn_successes = sum(1 for s in snapshots if s.nn_ok)
    ok = (
        last.status == "locked"
        and last.detected_ok is not False
        and locked_windows >= max(1, len(snapshots) // 2)
        and (not config.nn_enabled or nn_successes > 0)
    )
    print(
        f"summary: {locked_windows}/{len(snapshots)} locked; "
        f"last detected={last.detected_config} "
        f"expected={last.expected_config}"
    )
    if last.nn_enabled:
        if last.nn_ok:
            improvement = (
                "-" if last.ber_improvement_pct is None
                else f"{last.ber_improvement_pct:+.1f}%")
            speedup = (
                "-" if last.speedup_ratio is None
                else f"{last.speedup_ratio:.3f}x")
            print(
                f"neural: paired frames={last.paired_frames} "
                f"conv BER={last.paired_conv_ber:.6f} "
                f"nn BER={last.paired_nn_ber:.6f} "
                f"improvement={improvement}; "
                f"median conv={_fmt_ms(last.conv_time_median_ms)} ms "
                f"nn={_fmt_ms(last.nn_time_median_ms)} ms "
                f"(speedup={speedup}); "
                f"nn forward={_fmt_ms(last.nn_time_ms)} ms last window"
            )
        else:
            print(
                f"neural: no successful inference "
                f"({last.nn_error or 'unknown error'})",
                file=sys.stderr)
    if config.nn_enabled and nn_successes == 0:
        return 1
    if config.strict and not ok:
        return 1
    return 0


def run_headless_sweep(config: AppConfig) -> int:
    """Sweep RX gain while every TX parameter stays fixed."""
    from ofdm_txrx.rx.gain_sweep import (
        GainSweepPlan,
        GainSweepRunner,
        format_sweep_table,
        parse_gain_range,
    )

    try:
        gains = parse_gain_range(config.rx_gain_sweep)
        plan = GainSweepPlan(
            gains=gains,
            settle_s=config.sweep_settle_s,
            warmup_s=config.sweep_warmup_s,
            dwell_s=config.sweep_dwell_s,
            windows_per_point=config.sweep_windows,
            window_timeout_s=config.sweep_windows_timeout_s,
            include_nn=config.nn_enabled,
        )
    except ValueError as exc:
        print(f"sweep configuration error: {exc}", file=sys.stderr)
        return 2

    controller = Controller(config)
    if config.nn_enabled and controller.neural is None:
        print(
            "neural receiver unavailable: "
            f"{controller.neural_error}; use --no-nn to run the "
            "traditional receiver only",
            file=sys.stderr)
        return 2

    capability = controller.gain_sweep_capability
    if not capability.get("supported"):
        print(
            "the configured source has no RX gain control",
            file=sys.stderr)
        return 2

    print(
        "reference:",
        f"{controller.sequence.modulation}/{controller.sequence.pilot_config}",
        f"pilot_seed={controller.sequence.pilot_seed}",
        f"payload_seed={controller.sequence.payload_seed}",
        f"TX gain={config.tx_gain:g} dB (fixed)",
        f"device={'first available' if not config.device_args else config.device_args}",
    )
    if plan.windows_per_point > 0:
        collection = (
            f"windows={plan.windows_per_point} "
            f"(timeout {plan.resolve_window_timeout(config.process_hz):g}s)")
    else:
        collection = f"dwell={plan.dwell_s:g}s"
    print(
        "sweep:",
        f"{len(gains)} RX gain points {list(gains)}",
        f"settle={plan.settle_s:g}s warmup={plan.warmup_s:g}s "
        f"{collection}",
        f"estimated "
        f"{plan.estimated_duration_s(config.process_hz):.1f}s",
    )

    try:
        controller.start_source()
    except Exception as exc:
        print(f"UHD start failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 2
    try:
        runner = GainSweepRunner(
            controller,
            plan,
            output_base=config.sweep_output,
            plot=config.sweep_plot,
            on_status=print,
        )
        report = runner.run()
    except KeyboardInterrupt:
        print(
            "interrupted; the partial sweep was written",
            file=sys.stderr)
        return 130
    finally:
        controller.stop_source()

    points = report.get("points") or []
    if points:
        print()
        print(format_sweep_table(points))
    outputs = report.get("output") or {}
    for key, label in (("json", "JSON"), ("csv", "CSV"), ("png", "PNG")):
        if outputs.get(key):
            print(f"{label}: {outputs[key]}")
    if report.get("write_error"):
        print(
            f"report write failed: {report['write_error']}",
            file=sys.stderr)
    if report.get("restore_error"):
        print(
            "RX gain restore failed: "
            f"{report['restore_error']}", file=sys.stderr)
    if report.get("error"):
        print(f"sweep failed: {report['error']}", file=sys.stderr)
        return 1
    if report.get("cancelled"):
        return 130
    if not points:
        print("no sweep point completed", file=sys.stderr)
        return 1
    return 0


def main(argv=None, profile: Optional[str] = None) -> int:
    args = parse_args(argv)
    # Console entry points pin the link mode; the exported profile also
    # narrows the accepted --link-mode choices in config.py.
    if profile == "tx":
        args.link_mode = "tx_only"
    elif profile == "rx":
        args.link_mode = "rx_only"
    try:
        config = config_from_args(args)
    except ValueError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2

    if config.windows <= 0:
        print("--windows must be positive", file=sys.stderr)
        return 2

    if config.rx_gain_sweep:
        if not config.needs_rx:
            print("--rx-gain-sweep needs an RX link", file=sys.stderr)
            return 2
        return run_headless_sweep(config)

    if args.no_gui:
        if config.needs_rx:
            return run_headless(config)
        return run_tx_headless(config)

    try:
        from ofdm_txrx.app.gui import run_gui
    except Exception as exc:
        print(f"GUI unavailable: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("use --no-gui to run without Qt", file=sys.stderr)
        return 2
    return run_gui(config)


if __name__ == "__main__":
    raise SystemExit(main())

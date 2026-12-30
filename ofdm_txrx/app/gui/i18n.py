"""Lightweight Chinese/English strings for the desktop UI.

Chinese source strings double as lookup keys; the English table below is
the single place to edit a translation.  ``tests/test_i18n.py`` scans the
GUI modules for Chinese literals and fails when one has no entry here, so
new UI text cannot be added without a translation.

The language can be switched at runtime.  Static labels registered with
:func:`bind` are re-applied automatically; widgets whose text depends on
live state are re-rendered by each window/panel after the ``changed``
signal fires.
"""

from __future__ import annotations

import os
import weakref
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QObject, QSettings, pyqtSignal

LANGUAGES = ("zh", "en")
DEFAULT_LANGUAGE = "zh"

_LANG = DEFAULT_LANGUAGE
_INITIALIZED = False
_SETTINGS = ("luowave", "ofdm-txrx")

# ---------------------------------------------------------------------------
# English table (Chinese source string -> English)
# ---------------------------------------------------------------------------
_EN: Dict[str, str] = {
    # -- link modes / common ------------------------------------------------
    "单设备环回": "Loopback",
    "两台设备": "Two devices",
    "仅发送": "TX only",
    "仅接收": "RX only",
    "单设备环回（同机自发自收）": "Loopback (one device, TX+RX)",
    "两台设备（TX/RX 分开）": "Two devices (separate TX/RX)",
    "已停止": "Stopped",
    "运行中": "Running",
    "未启动": "Not started",
    "就绪": "Ready",
    "取消": "Cancel",
    "刷新": "Refresh",
    "关闭": "Off",
    "已关闭": "Off",
    "应用并重建": "Apply & rebuild",
    "开始扫描": "Start sweep",
    "选择…": "Browse…",
    "首个可用设备": "First available device",
    "差异": "Mismatch",
    "一致": "Match",
    "未回读": "No readback",
    "采样率": "Sample rate",
    "设备": "Device",
    # -- TX panel -----------------------------------------------------------
    "实验配置": "Experiment config",
    "调制 / 导频": "Modulation / pilots",
    "链路模式": "Link mode",
    "调制方式": "Modulation",
    "导频样式": "Pilot pattern",
    "导频种子": "Pilot seed",
    "载荷种子": "Payload seed",
    "中心频率": "Center frequency",
    "TX 采样率": "TX sample rate",
    "RX 采样率": "RX sample rate",
    "TX 增益": "TX gain",
    "RX 增益": "RX gain",
    "超帧同步头": "Superframe sync header",
    "种子": "Seed",
    "修改配置后点击应用：重建参考帧并重新打开设备。": (
        "Change settings, then Apply: rebuild the reference frame and "
        "reopen the device."),
    "链路模式已切换，点击“应用并重建”后生效。": (
        "Link mode changed; click “Apply & rebuild” to take effect."),
    "UHD 设备": "UHD device",
    "自动发现": "Auto discover",
    "发射控制": "TX control",
    "运行控制": "Run control",
    "启动 TX": "Start TX",
    "停止 TX": "Stop TX",
    "仅接收模式": "RX-only mode",
    "TX 频谱（DAC 前）": "TX spectrum (pre-DAC)",
    "1024 点 Hann · 20 Hz 刷新": "1024-point Hann · 20 Hz refresh",
    "基带频率 (MHz) · 功率 (dBFS)": "Baseband freq (MHz) · Power (dBFS)",
    "TX 峰值 — · RMS — dBFS": "TX peak — · RMS — dBFS",
    "发射链路": "TX stream",
    "主机侧送样统计": "Host-side sample delivery",
    "设备回读": "Device readback",
    "设备未启动（无回读）": "Device not started (no readback)",
    "帧长": "Frame length",
    "数据 RE": "Data RE",
    "bits / 帧": "bits / frame",
    "TX 峰值": "TX peak",
    "已发送": "Sent",
    "最后发送": "Last send",
    "send 停顿": "Send stalls",
    "burst 重开": "Burst restarts",
    "启动重开": "Startup retries",
    "送样状态": "Delivery state",
    "TX 运行中": "TX running",
    "尚未启动": "Not started",
    "  ·  超帧同步头": "  ·  sync header",
    "● 已发现 {n} 台 UHD 设备": "● Found {n} UHD device(s)",
    "已发现 {n} 台": "Found {n}",
    "未发现 UHD 设备，请检查连接后点击“刷新”": (
        "No UHD device found. Check the connection and click “Refresh”."),
    "未发现设备": "No device found",
    "TX/环回设备": "TX / loopback device",
    "RX 设备": "RX device",
    "（未发现 UHD 设备）": "(no UHD device found)",
    "{label}当前选择：{target}": "{label} (current: {target})",
    "设备实际值异于请求：": "Device values differ from the request: ",
    "与实际硬件一致，无需重新应用。": (
        "Matches the hardware; no need to reapply."),
    "设备已停止，以下为上次回读。": (
        "Device stopped; showing the last readback."),
    "实际 {actual} / 请求 {requested}": (
        "Actual {actual} / requested {requested}"),
    "（重采样 ×{ratio:.6f}）": " (resampled ×{ratio:.6f})",
    "{gain} / 请求 {requested} dB": "{gain} / requested {requested} dB",
    "● 正常": "● OK",
    "● 关注": "● Attention",
    "错误: {message}": "Error: {message}",
    "TX 流: 已发送 {sent}, send 停顿 {stalls}, burst 重开 {restarts}, "
    "最后发送 {age} 前": (
        "TX stream: sent {sent}, send stalls {stalls}, burst restarts "
        "{restarts}, last send {age} ago"),
    ", 启动重开 {retries}": ", startup retries {retries}",
    "TX 峰值 {peak:.3f} · RMS {rms:.1f} dBFS": (
        "TX peak {peak:.3f} · RMS {rms:.1f} dBFS"),
    "{modulation}/{pilot}{header}  ·  {state}": (
        "{modulation}/{pilot}{header}  ·  {state}"),
    "{modulation} · {pilot}": "{modulation} · {pilot}",
    "RX 天线 {antenna} · 通道 {channel} · 来自启动配置": (
        "RX antenna {antenna} · channel {channel} · from startup config"),
    # TX tooltips
    "loopback：同一台 USRP 用一根 MultiUSRP 句柄同时收发，需要 TX/RX 到 "
    "RX2 的衰减。\ntx_only / rx_only：只启动发送或只启动接收。": (
        "loopback: one USRP handles TX and RX through a single MultiUSRP "
        "handle; attenuate TX/RX to RX2.\ntx_only / rx_only: start only "
        "TX or only RX."),
    "射频中心频率，TX/RX 共用；环回和两台设备模式下两侧使用同一设置。修改后需点击"
    "“应用并重建”。": (
        "RF center frequency shared by TX and RX; both sides use this "
        "setting in loopback and two-device modes. Click “Apply & rebuild” "
        "after changing it."),
    "TX 目标/DSP 采样率，决定空口 OFDM 时基（帧长、CP、子载波间隔）。与 RX 目标"
    "采样率联动。": (
        "TX target/DSP sample rate; sets the air-interface OFDM timing "
        "(frame length, CP, subcarrier spacing). Linked to the RX rate."),
    "RX 目标/DSP 采样率，同时作为同步器/CFO 换算使用的 fs。修改后需点击“应用并"
    "重建”重新配置设备。": (
        "RX target/DSP sample rate, also used as fs for the synchronizer "
        "and CFO conversion. Click “Apply & rebuild” after changing it."),
    "在每个 16 帧载荷周期前插入同步头（前导+LTF），接收端据此完成粗同步、CFO "
    "捕获和 SFO 估计，适用于两台独立设备。启用后处理窗口自动扩展到一个完整超帧。": (
        "Insert a sync header (preamble + LTF) before every 16-frame "
        "payload period so the receiver can do coarse sync, CFO acquisition "
        "and SFO estimation; intended for two independent devices. "
        "Enabling it extends the processing window to a full superframe."),
    "同步头伪随机序列（前导+LTF）的种子，TX/RX 必须一致。": (
        "Seed of the sync-header pseudo-random sequence (preamble + LTF); "
        "TX and RX must match."),
    "仅在仅接收模式下使用；环回模式与 TX 共用同一设备句柄。": (
        "Only used in RX-only mode; loopback shares the TX device handle."),
    # -- RX panel -----------------------------------------------------------
    "接收控制": "RX control",
    "启动接收": "Start RX",
    "停止接收": "Stop RX",
    "重置统计": "Reset stats",
    "RX 增益扫描…": "RX gain sweep…",
    "DeepRx 神经接收机": "DeepRx receiver",
    "ONNX Runtime · best_model.onnx · warm-up 1 次": (
        "ONNX Runtime · best_model.onnx · warm-up 1"),
    "RX 功率谱 / 瀑布图": "RX spectrum / waterfall",
    "时间": "Time",
    "RF 频率 (MHz)": "RF frequency (MHz)",
    "噪声底 — dBFS · 最新在上": "Noise floor — dBFS · newest on top",
    "均衡后星座图": "Equalized constellation",
    "LMMSE 均衡 · 8000 点抽样": "LMMSE · 8000 samples",
    "同步 / 质量": "Sync / quality",
    "状态": "Status",
    "导频 检测 / 期望": "Pilots detected / expected",
    "帧索引 / 定时": "Frame index / timing",
    "置信度 / 有效比": "Confidence / valid ratio",
    "同步头": "Sync header",
    "DeepRx 对比": "DeepRx comparison",
    "BER 对比:": "BER comparison:",
    "耗时对比:": "Timing comparison:",
    "模型": "Model",
    "已启用": "Enabled",
    "未启用": "Disabled",
    "指标阈值": "Metric threshold",
    "有效比": "Valid ratio",
    "测量帧数": "Measurement frames",
    "启用后处理窗口自动扩展到一个完整超帧，适用于两台独立设备。": (
        "Enabling this extends the processing window to a full superframe; "
        "intended for two independent devices."),
    "加载失败: {error}": "Load failed: {error}",
    "加载失败": "Load failed",
    "{provider} | {model} | 等待同步": "{provider} | {model} | waiting for sync",
    "ONNX Runtime · {model} · warm-up 1 次": (
        "ONNX Runtime · {model} · warm-up 1"),
    "正在加载 DeepRx…": "Loading DeepRx…",
    "加载中": "Loading",
    "噪声底 {value:.0f} dBFS · 最新在上": (
        "Noise floor {value:.0f} dBFS · newest on top"),
    "RX 运行中": "RX running",
    "仅发送模式（无接收）": "TX-only mode (no RX)",
    "无接收": "No RX",
    "仅发送模式": "TX-only mode",
    "RX 增益扫描中…": "RX gain sweep running…",
    "扫描中": "Sweeping",
    "增益扫描中": "Gain sweep running",
    "BER（传统接收机）:": "BER (conventional RX):",
    "耗时（LMMSE）:": "Timing (LMMSE):",
    "错误: {error}": "Error: {error}",
    "错误": "Error",
    "等待锁定": "Waiting for lock",
    "等待首个 DeepRx 结果": "Waiting for the first DeepRx result",
    "LMMSE={conv}  DeepRx={nn}  改善={improvement}  (配对 {paired} 帧, "
    "{good}/{total})": (
        "LMMSE={conv}  DeepRx={nn}  improvement={improvement}  "
        "(paired {paired} frames, {good}/{total})"),
    "等待计时…": "Waiting for timing…",
    "中位 LMMSE={lmmse} ms  DeepRx={nn} ms  速度比(LMMSE/DeepRx)={speedup}": (
        "median LMMSE={lmmse} ms  DeepRx={nn} ms  "
        "speedup (LMMSE/DeepRx)={speedup}"),
    "等待首个测量窗口": "Waiting for the first measurement window",
    "累计={total}  窗口={window}  本窗口 {good}/{bits} bit": (
        "total={total}  window={window}  this window {good}/{bits} bit"),
    "中位={median} ms  p95={p95} ms": "median={median} ms  p95={p95} ms",
    # RX tooltips
    "固定 TX 增益、调制方式、导频样式、导频种子和载荷种子，只扫描 RX 增益，生成"
    "指标表格和折线图。": (
        "Hold TX gain, modulation, pilot pattern and seeds fixed; sweep only "
        "RX gain and produce a metrics table and line charts."),
    "默认启用 ONNX Runtime 上的 DeepRx，启动接收时与 LMMSE 在同一帧上对比 BER "
    "和 grid→bits 耗时；取消勾选可只跑传统接收机。": (
        "DeepRx on ONNX Runtime is enabled by default; on start it compares "
        "BER and grid→bits timing with LMMSE on the same frame. Uncheck to "
        "run the conventional receiver only."),
    "cpu/cuda 使用 ONNX Runtime 加载 .onnx；tensorrt 直接加载 deeprx 导出的 "
    "FP16 .engine，不需要现场构建。": (
        "cpu/cuda load the .onnx model through ONNX Runtime; tensorrt loads "
        "the FP16 .engine exported by deeprx directly, with no on-site build."),
    # -- RX-only window -----------------------------------------------------
    "处理参数": "Processing parameters",
    "同步器 / 处理窗口": "Synchronizer / processing window",
    "K 帧": "K frames",
    "窗口帧数": "Window frames",
    "处理速率": "Process rate",
    "同步头阈值": "Header threshold",
    "有效比阈值": "Valid-ratio threshold",
    "OFDM 仅接收": "OFDM RX only",
    "DeepRx 参数 / 同步": "DeepRx params / sync",
    # -- TX-only window -----------------------------------------------------
    "OFDM 仅发送": "OFDM TX only",
    "参考波形 / 采样率": "Reference waveform / sample rate",
    # -- main window / nav --------------------------------------------------
    "OFDM 收发链路": "OFDM TX/RX link",
    "RX 增益扫描": "RX gain sweep",
    "固定 TX 参数": "Fixed TX parameters",
    "单设备环回 · DeepRx": "Loopback · DeepRx",
    "两台设备 · DeepRx": "Two devices · DeepRx",
    "仅发送 · DeepRx": "TX only · DeepRx",
    "仅接收 · DeepRx": "RX only · DeepRx",
    "启动发射": "start TX",
    "启动接收": "start RX",
    "链路模式尚未应用": "Link mode not applied",
    "链路模式已切换为“{mode}”，请先点击“应用并重建”，再{action}。": (
        "Link mode is set to “{mode}”. Click “Apply & rebuild” before you "
        "{action}."),
    "配置错误": "Configuration error",
    "TX 启动失败": "TX start failed",
    "RX 启动失败": "RX start failed",
    "DeepRx 加载失败": "DeepRx load failed",
    "DeepRx 加载失败，仅运行传统接收机: {error}": (
        "DeepRx failed to load; running the conventional receiver only: "
        "{error}"),
    "当前 UHD 设备没有 RX 增益控制，无法扫描。": (
        "The current UHD device has no RX gain control; cannot sweep."),
    "扫描准备失败": "Sweep preparation failed",
    "TensorRT: 正在加载 engine…": "TensorRT: loading engine…",
    "正在应用并重建…": "Applying and rebuilding…",
    # -- log messages -------------------------------------------------------
    "参考帧重建 · {modulation} / {pilot}": (
        "Reference rebuilt · {modulation} / {pilot}"),
    "{mode}模式启动": "{mode} mode started",
    "应用失败: {error}": "Apply failed: {error}",
    "应用并重建完成：{modulation} / {pilot}": (
        "Apply & rebuild complete: {modulation} / {pilot}"),
    "启动失败: {error}": "Start failed: {error}",
    "source started · 帧长 {frame_len}": (
        "source started · frame length {frame_len}"),
    "DSP worker 启动 · {rate} Hz": "DSP worker started · {rate} Hz",
    "DSP worker 停止": "DSP worker stopped",
    "{provider} · 已启用": "{provider} · enabled",
    "扫描准备失败: {error}": "Sweep preparation failed: {error}",
    "RX 增益扫描开始 · 固定 TX 参数": (
        "RX gain sweep started · fixed TX parameters"),
    "RX 增益扫描结束": "RX gain sweep finished",
    "仅接收模式启动": "RX-only mode started",
    "仅发送模式启动": "TX-only mode started",
    "{modulation} · {pilot} · 窗口 {frames} 帧": (
        "{modulation} · {pilot} · window {frames} frames"),
    "{freq:.3f} MHz · {rate:.3f} Msps · {gain:g} dB": (
        "{freq:.3f} MHz · {rate:.3f} Msps · {gain:g} dB"),
    "{freq:.3f} MHz · {rate:.3f} Msps · TX {tx_gain:g} / RX {rx_gain:g} dB": (
        "{freq:.3f} MHz · {rate:.3f} Msps · TX {tx_gain:g} / "
        "RX {rx_gain:g} dB"),
    "{mode} · DeepRx": "{mode} · DeepRx",
    # -- gain sweep ---------------------------------------------------------
    "RX 请求 (dB)": "RX req (dB)",
    "RX 实际 (dB)": "RX act (dB)",
    "同步 成功/窗口": "Sync ok/win",
    "采集 完成/目标": "Acquire done/target",
    "备注": "Note",
    "扫描设置": "Sweep settings",
    "固定 TX 参数 · 只扫描 RX 增益": (
        "Fixed TX parameters · sweep RX gain only"),
    "RX 增益范围 (dB)": "RX gain range (dB)",
    "按时间": "By duration",
    "按窗口数": "By windows",
    " 窗": " win",
    "采集方式": "Capture mode",
    "稳定": "Settle",
    "预热": "Warm-up",
    "采集": "Capture",
    "每点时长 (s)": "Dwell (s)",
    "留空 = ~/ofdm_tx_rx_gain_sweep/sweep_<时间戳>": (
        "Empty = ~/ofdm_tx_rx_gain_sweep/sweep_<timestamp>"),
    "输出路径": "Output path",
    "同一帧上对比 LMMSE / DeepRx": "Compare LMMSE / DeepRx on the same frame",
    "固定参数": "Fixed parameters",
    "扫描明细": "Sweep details",
    "按 RX 增益排序 · 最佳点已标记": (
        "Sorted by RX gain · best point marked"),
    "0 错误点按 1 / bits 画在图上的空心标记；采集超时的点会在「采集」列追加"
    "“超时”。": (
        "Zero-error points are drawn as hollow markers at 1 / bits; "
        "timed-out points append “timeout” to the Capture column."),
    "BER / SNR / 耗时": "BER / SNR / timing",
    "LMMSE vs DeepRx · 实时更新": "LMMSE vs DeepRx · live",
    "RX 增益 (dB)": "RX gain (dB)",
    "BER vs RX 增益": "BER vs RX gain",
    "平均解码耗时 vs RX 增益": "Mean decode time vs RX gain",
    "扫描报告输出": "Sweep report output",
    "JSON (*.json);;所有文件 (*)": "JSON (*.json);;All files (*)",
    "调制={modulation}  导频样式={pilot}  导频种子={pilot_seed}  "
    "载荷种子={payload_seed}  TX 增益={gain}  UHD 设备={device}": (
        "Mod={modulation}  Pilots={pilot}  Pilot seed={pilot_seed}  "
        "Payload seed={payload_seed}  TX gain={gain}  UHD device={device}"),
    "调制": "Modulation",
    "采满指定窗口数即停止，超时自动结束": (
        "Stops after the requested windows; times out automatically"),
    "按采集时长停止": "Stops after the capture duration",
    "，每点 {windows} 窗（超时 {timeout:g} s）": (
        ", {windows} windows per point (timeout {timeout:g} s)"),
    "，每点采集 {dwell:g} s": ", {dwell:g} s capture per point",
    "{points} 个点{detail}，预计 {total:.1f} s": (
        "{points} points{detail}, estimated {total:.1f} s"),
    "预计剩余 {seconds:.1f} s": "~{seconds:.1f} s remaining",
    "正在取消…": "Cancelling…",
    "扫描中断：{error}": "Sweep interrupted: {error}",
    "扫描已取消（已完成的数据已保存）": (
        "Sweep cancelled (finished data saved)"),
    "（{count} 个点采集超时）": " ({count} point(s) timed out)",
    "扫描完成{suffix}": "Sweep complete{suffix}",
    "恢复原 RX 增益失败：{error}": (
        "Failed to restore the original RX gain: {error}"),
    "写文件失败: {error}": "Failed to write file: {error}",
    " (失败 {count})": " (failed {count})",
    " 超时": " timeout",
    "扫描参数错误": "Sweep parameter error",
    "TX 未启动": "TX not started",
    "请先启动 TX / 数据源再扫描 RX 增益。": (
        "Start TX / the data source before sweeping RX gain."),
    "不支持": "Not supported",
    "当前数据源没有 RX 增益控制。": (
        "The current source has no RX gain control."),
    "扫描进行中": "Sweep running",
    "扫描仍在进行，是否取消并关闭？已完成的数据会先保存。": (
        "The sweep is still running. Cancel and close? Finished data will "
        "be saved first."),
    "仍在停止": "Still stopping",
    "扫描线程尚未退出，请稍后再关闭窗口。": (
        "The sweep thread has not exited yet; try closing again shortly."),
    "RX 增益扫描 — 固定 TX 参数": "RX gain sweep — fixed TX parameters",
    # sweep tooltips
    "RX 增益范围，格式 start:end:step（如 10:50:10），或逗号分隔的具体值（如 "
    "10,20,35）。": (
        "RX gain range as start:end:step (e.g. 10:50:10) or a comma-separated "
        "list (e.g. 10,20,35)."),
    "按时间：每点采集固定时长；按窗口数：采集固定数量的独立窗口，完成即停止（超时"
    "保护会自动生效）。": (
        "By duration: capture a fixed time per point. By windows: capture a "
        "fixed number of independent windows and stop when done (a timeout "
        "guard applies automatically)."),
    "固定窗口模式下每个增益点采集的窗口数。重复的同一窗口会被跳过，不计入目标。": (
        "Windows to capture per gain point in fixed-window mode. Duplicate "
        "windows are skipped and do not count toward the target."),
    # -- log card / brand ---------------------------------------------------
    "运行日志": "Event log",
    "最新在上 · 保留 50 行": "Newest first · 50 lines kept",
    "LUO WAVE 珞光电子": "LUO WAVE",
}

# Same Chinese key, different English depending on where it is used.
_EN_CTX: Dict[Tuple[str, str], str] = {
    ("关闭", "button"): "Close",
    ("关闭", "state"): "Off",
    ("运行中", "state"): "Running",
    ("运行中", "control"): "Running",
}

# ---------------------------------------------------------------------------
# Language state
# ---------------------------------------------------------------------------
class _Bus(QObject):
    changed = pyqtSignal(str)


_bus = _Bus()
changed = _bus.changed


def language() -> str:
    return _LANG


def tr(key: str, ctx: Optional[str] = None) -> str:
    """Return ``key`` in the current language (identity for Chinese)."""
    if _LANG == "zh":
        return key
    if ctx is not None:
        text = _EN_CTX.get((key, ctx))
        if text is not None:
            return text
    return _EN.get(key, key)


def format_tr(key: str, **kwargs) -> str:
    """Translate a template and format its named placeholders."""
    return tr(key).format(**kwargs)


def tr_text(text: str) -> str:
    """Translate an already-built runtime string when an exact key exists."""
    if _LANG == "zh":
        return text
    return _EN.get(text, text)


# ---------------------------------------------------------------------------
# Widget binding registry (weak references: windows may be recreated)
# ---------------------------------------------------------------------------
# Each entry: (widget_ref, weak method or None, key, context, setter name)
_BINDINGS: List[Tuple[weakref.ref, Optional[weakref.WeakMethod],
                      str, Optional[str], str]] = []


def _apply(widget, key: str, ctx: Optional[str], setter: str) -> None:
    getattr(widget, setter)(tr(key, ctx))


def bind(widget, key: str, ctx: Optional[str] = None,
         setter: str = "setText"):
    """Immediately translate ``widget`` and re-apply on language changes."""
    _BINDINGS.append(
        (weakref.ref(widget), None, key, ctx, setter))
    try:
        _apply(widget, key, ctx, setter)
    except RuntimeError:  # pragma: no cover - destroyed C++ object
        pass
    return widget


def bind_tooltip(widget, key: str, ctx: Optional[str] = None):
    return bind(widget, key, ctx, "setToolTip")


def bind_method(widget, method) -> None:
    """Re-run a bound method (e.g. ``Card._apply_title``) on language change."""
    _BINDINGS.append((weakref.ref(widget), weakref.WeakMethod(method),
                      "", None, ""))
    try:
        method()
    except RuntimeError:  # pragma: no cover - destroyed C++ object
        pass


def unbind(widget) -> None:
    """Drop all bindings attached to ``widget`` (for dynamic text)."""
    _BINDINGS[:] = [entry for entry in _BINDINGS if entry[0]() is not widget]


def retranslate_all() -> None:
    alive = []
    for entry in _BINDINGS:
        ref, method_ref, key, ctx, setter = entry
        widget = ref()
        if widget is None:
            continue
        try:
            if method_ref is not None:
                method = method_ref()
                if method is not None:
                    method()
            else:
                _apply(widget, key, ctx, setter)
        except RuntimeError:  # pragma: no cover - destroyed C++ object
            continue
        alive.append(entry)
    _BINDINGS[:] = alive


# ---------------------------------------------------------------------------
# Switching / persistence
# ---------------------------------------------------------------------------
def _settings() -> QSettings:
    org, app = _SETTINGS
    return QSettings(org, app)


def set_language(lang: str, persist: Optional[bool] = None) -> None:
    """Switch language, re-render bound widgets and notify listeners.

    ``persist=None`` writes the setting only after :func:`initialize` has
    run, so unit tests stay independent of the user's saved preference.
    """
    global _LANG
    if lang not in LANGUAGES:
        raise ValueError(f"unsupported language: {lang}")
    _LANG = lang
    retranslate_all()
    if persist is True or (persist is None and _INITIALIZED):
        try:
            _settings().setValue("ui/language", lang)
        except Exception:  # pragma: no cover - settings backend unavailable
            pass
    changed.emit(lang)


def initialize() -> None:
    """Load the saved preference at startup.

    ``OFDM_UI_LANG`` overrides the stored value (useful for screenshots and
    headless rendering).  Never call this from tests: construction defaults
    to Chinese and does not touch QSettings.
    """
    global _INITIALIZED
    _INITIALIZED = True
    env = os.environ.get("OFDM_UI_LANG", "").strip().lower()
    lang = ""
    if env in LANGUAGES:
        lang = env
    else:
        try:
            lang = str(_settings().value("ui/language", "") or "").lower()
        except Exception:  # pragma: no cover - settings backend unavailable
            lang = ""
    if lang in LANGUAGES:
        set_language(lang, persist=False)


def reset_for_tests() -> None:
    """Return to the default state without writing QSettings."""
    global _LANG, _INITIALIZED
    _LANG = DEFAULT_LANGUAGE
    _INITIALIZED = False
    _BINDINGS.clear()

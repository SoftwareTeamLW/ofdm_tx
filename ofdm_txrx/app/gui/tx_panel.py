"""TX reference-frame controls."""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, Optional

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ofdm_txrx.app.config import LINK_MODES, AppConfig
from ofdm_txrx.app.gui import i18n
from ofdm_txrx.core.dsp_utils import MODULATION_CONFIG, PILOT_CONFIGS
from ofdm_txrx.core.reference import TxSequence
from ofdm_txrx.core.device import discover_uhd_devices
from ofdm_txrx.core.spectrum import compute_spectrum
from ofdm_txrx.app.gui.theme import (
    Badge,
    Card,
    CH2,
    ERR,
    Field,
    KVLine,
    MUTED,
    OK,
    StatItem,
    StatStrip,
    WARN,
    apply_theme,
    divider,
    style_plot,
    style_plot_widget,
)

_LINK_MODE_LABELS = {
    "loopback": "单设备环回（同机自发自收）",
    "two_device": "两台设备（TX/RX 分开）",
    "tx_only": "仅发送",
    "rx_only": "仅接收",
}


class TxPanel(QWidget):
    """Modulation / pilot-pattern selection and TX source controls.

    The panel owns several independent cards so a window can place the
    config, device and run-control cards in a left rail while keeping the
    spectrum card in the centre column.
    """

    apply_requested = pyqtSignal(dict)
    start_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    link_mode_changed = pyqtSignal(str)

    TX_NFFT = 1024
    TX_HOP = 32

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        apply_theme()
        self.config = config
        self._sequence: Optional[TxSequence] = None
        self._waveform_buffer: Optional[np.ndarray] = None
        self._frame_len = 0
        self._tx_phase = 0
        self._tx_rate = float(config.geometry.fs)
        self._tx_freqs_mhz: Optional[np.ndarray] = None
        self._tx_available = True
        self._running = False
        self._devices: list = []
        self._device_error: Optional[str] = None
        self._last_summary: Optional[Dict[str, object]] = None
        self._last_report: Dict[str, object] = {}
        self._last_error: Optional[str] = None
        self._build()
        self._load_from_config(config)

    # -- construction ----------------------------------------------------
    @staticmethod
    def _add_field(grid: QGridLayout, row: int, col: int, label: str,
                   widget: QWidget, span: int = 1) -> None:
        grid.addWidget(Field(label, widget), row, col, 1, span)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(9)

        self.config_card = Card("实验配置", "◈", "调制 / 导频")
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(7)
        grid.setVerticalSpacing(6)

        self.link_mode_combo = QComboBox()
        # English link-mode labels are much longer than the Chinese ones;
        # size against a nominal length so the fixed-width rail never has
        # to widen (and clip) around them.
        self.link_mode_combo.setMinimumContentsLength(10)
        self.link_mode_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        # "两台设备" needs a second USRP and is no longer offered in the
        # GUI.  Keep it selectable only when this process was explicitly
        # started in that mode (``--link-mode two_device``), so the combo
        # never silently falls back to loopback while the config says
        # otherwise.
        modes = [mode for mode in LINK_MODES if mode != "two_device"]
        if (self.config.link_mode == "two_device"
                and "two_device" in LINK_MODES):
            modes.append("two_device")
        self._link_modes = modes
        for mode in modes:
            self.link_mode_combo.addItem(
                i18n.tr(_LINK_MODE_LABELS[mode]), mode)
        i18n.bind_tooltip(
            self.link_mode_combo,
            "loopback：同一台 USRP 用一根 MultiUSRP 句柄同时收发，"
            "需要 TX/RX 到 RX2 的衰减。\n"
            "tx_only / rx_only：只启动发送或只启动接收。")
        self.link_mode_field = Field("链路模式", self.link_mode_combo)
        grid.addWidget(self.link_mode_field, 0, 0, 1, 2)

        self.modulation_combo = QComboBox()
        self.modulation_combo.addItems(tuple(MODULATION_CONFIG))
        self._add_field(grid, 1, 0, "调制方式", self.modulation_combo)

        self.pilot_combo = QComboBox()
        self.pilot_combo.addItems(tuple(PILOT_CONFIGS))
        self._add_field(grid, 1, 1, "导频样式", self.pilot_combo)

        self.pilot_seed_spin = QSpinBox()
        self.pilot_seed_spin.setRange(0, 2 ** 31 - 1)
        self._add_field(grid, 2, 0, "导频种子", self.pilot_seed_spin)

        self.payload_seed_spin = QSpinBox()
        self.payload_seed_spin.setRange(0, 2 ** 31 - 1)
        self._add_field(grid, 2, 1, "载荷种子", self.payload_seed_spin)

        self.freq_spin = QDoubleSpinBox()
        self.freq_spin.setRange(1.0, 7200.0)
        self.freq_spin.setDecimals(3)
        self.freq_spin.setSingleStep(10.0)
        self.freq_spin.setSuffix(" MHz")
        i18n.bind_tooltip(
            self.freq_spin,
            "射频中心频率，TX/RX 共用；环回和两台设备模式下两侧使用"
            "同一设置。修改后需点击“应用并重建”。")
        self._add_field(grid, 3, 0, "中心频率", self.freq_spin, 2)

        self.tx_rate_spin = QDoubleSpinBox()
        self.tx_rate_spin.setRange(0.1, 400.0)
        self.tx_rate_spin.setDecimals(3)
        self.tx_rate_spin.setSingleStep(1.92)
        self.tx_rate_spin.setSuffix(" MHz")
        i18n.bind_tooltip(
            self.tx_rate_spin,
            "TX 目标/DSP 采样率，决定空口 OFDM 时基（帧长、CP、子载波"
            "间隔）。与 RX 目标采样率联动。")
        self.tx_rate_field = Field("TX 采样率", self.tx_rate_spin)
        grid.addWidget(self.tx_rate_field, 4, 0)

        self.rx_rate_spin = QDoubleSpinBox()
        self.rx_rate_spin.setRange(0.1, 400.0)
        self.rx_rate_spin.setDecimals(3)
        self.rx_rate_spin.setSingleStep(1.92)
        self.rx_rate_spin.setSuffix(" MHz")
        i18n.bind_tooltip(
            self.rx_rate_spin,
            "RX 目标/DSP 采样率，同时作为同步器/CFO 换算使用的 fs。"
            "修改后需点击“应用并重建”重新配置设备。")
        self.rx_rate_field = Field("RX 采样率", self.rx_rate_spin)
        grid.addWidget(self.rx_rate_field, 4, 1)

        self.tx_gain_spin = QDoubleSpinBox()
        self.tx_gain_spin.setRange(0.0, 100.0)
        self.tx_gain_spin.setDecimals(1)
        self.tx_gain_spin.setSingleStep(0.5)
        self.tx_gain_spin.setSuffix(" dB")
        self.tx_gain_field = Field("TX 增益", self.tx_gain_spin)
        grid.addWidget(self.tx_gain_field, 5, 0)

        self.rx_gain_spin = QDoubleSpinBox()
        self.rx_gain_spin.setRange(0.0, 100.0)
        self.rx_gain_spin.setDecimals(1)
        self.rx_gain_spin.setSingleStep(0.5)
        self.rx_gain_spin.setSuffix(" dB")
        self.rx_gain_field = Field("RX 增益", self.rx_gain_spin)
        grid.addWidget(self.rx_gain_field, 5, 1)

        sync_row = QWidget()
        sync_layout = QHBoxLayout(sync_row)
        sync_layout.setContentsMargins(0, 0, 0, 0)
        sync_layout.setSpacing(5)
        self.sync_header_check = QCheckBox()
        i18n.bind(self.sync_header_check, "超帧同步头")
        i18n.bind_tooltip(
            self.sync_header_check,
            "在每个 16 帧载荷周期前插入同步头（前导+LTF），接收端据此"
            "完成粗同步、CFO 捕获和 SFO 估计，适用于两台独立设备。"
            "启用后处理窗口自动扩展到一个完整超帧。")
        self.header_seed_spin = QSpinBox()
        self.header_seed_spin.setRange(0, 2 ** 31 - 1)
        # The English checkbox caption is wide; a compact seed box keeps
        # the whole row inside the fixed-width rail.
        self.header_seed_spin.setFixedWidth(72)
        i18n.bind_tooltip(
            self.header_seed_spin,
            "同步头伪随机序列（前导+LTF）的种子，TX/RX 必须一致。")
        seed_label = QLabel("种子")
        i18n.bind(seed_label, "种子")
        seed_label.setProperty("role", "caption")
        sync_layout.addWidget(self.sync_header_check, 1)
        sync_layout.addWidget(seed_label)
        sync_layout.addWidget(self.header_seed_spin)
        grid.addWidget(sync_row, 6, 0, 1, 2)
        self.config_card.body_layout.addLayout(grid)
        self._config_grid = grid

        # Apply belongs with the controls it applies: modulation / pilot /
        # rate / gain / device all live in this card.
        self.config_card.body_layout.addWidget(divider())
        self.apply_button = QPushButton()
        i18n.bind(self.apply_button, "应用并重建")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setMinimumHeight(28)
        self.config_card.body_layout.addWidget(self.apply_button)
        self.apply_hint = QLabel()
        i18n.bind(
            self.apply_hint,
            "修改配置后点击应用：重建参考帧并重新打开设备。")
        self.apply_hint.setProperty("role", "caption")
        self.apply_hint.setWordWrap(True)
        self.config_card.body_layout.addWidget(self.apply_hint)

        # -- UHD devices -------------------------------------------------
        self.device_card = Card("UHD 设备", "⌁", "自动发现")
        self.device_combo = QComboBox()
        self.device_combo.setMinimumContentsLength(8)
        self.device_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.refresh_devices_button = QPushButton()
        i18n.bind(self.refresh_devices_button, "刷新")
        self.refresh_devices_button.setProperty("variant", "info")
        tx_row = QWidget()
        tx_row_layout = QHBoxLayout(tx_row)
        tx_row_layout.setContentsMargins(0, 0, 0, 0)
        tx_row_layout.setSpacing(5)
        tx_row_layout.addWidget(self.device_combo, 1)
        tx_row_layout.addWidget(self.refresh_devices_button)
        self.tx_device_field = Field("UHD 设备", tx_row)
        self.device_card.body_layout.addWidget(self.tx_device_field)
        self.rx_device_combo = QComboBox()
        self.rx_device_combo.setMinimumContentsLength(8)
        self.rx_device_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        i18n.bind_tooltip(
            self.rx_device_combo,
            "仅在仅接收模式下使用；环回模式与 TX 共用同一设备句柄。")
        self.refresh_devices_button_rx = QPushButton()
        i18n.bind(self.refresh_devices_button_rx, "刷新")
        self.refresh_devices_button_rx.setProperty("variant", "info")
        rx_row = QWidget()
        rx_row_layout = QHBoxLayout(rx_row)
        rx_row_layout.setContentsMargins(0, 0, 0, 0)
        rx_row_layout.setSpacing(5)
        rx_row_layout.addWidget(self.rx_device_combo, 1)
        rx_row_layout.addWidget(self.refresh_devices_button_rx)
        self.rx_device_field = Field("UHD 设备", rx_row)
        self.device_card.body_layout.addWidget(self.rx_device_field)
        self.device_hint = QLabel("")
        self.device_hint.setWordWrap(True)
        self.device_hint.setProperty("role", "caption")
        self.device_card.body_layout.addWidget(self.device_hint)
        self.rx_device_hint = QLabel("")
        self.rx_device_hint.setWordWrap(True)
        self.rx_device_hint.setProperty("role", "caption")
        self.device_card.body_layout.addWidget(self.rx_device_hint)

        # -- run control ---------------------------------------------------
        self.control_card = Card("发射控制", "▶")
        self.control_note = "已停止"
        self.control_card.set_note(self.control_note)
        self.start_button = QPushButton()
        i18n.bind(self.start_button, "启动 TX")
        self.start_button.setProperty("variant", "start")
        self.stop_button = QPushButton()
        i18n.bind(self.stop_button, "停止 TX")
        self.stop_button.setProperty("variant", "stop")
        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(6)
        button_row.addWidget(self.start_button, 1)
        button_row.addWidget(self.stop_button, 1)
        self.control_card.body_layout.addLayout(button_row)
        self.info_label = QLabel(i18n.tr("尚未启动"))
        self.info_label.setWordWrap(True)
        self.info_label.setProperty("role", "valueSmall")
        self.control_card.body_layout.addWidget(self.info_label)

        # -- spectrum card -------------------------------------------------
        self.spectrum_card = Card(
            "TX 频谱（DAC 前）", "▤", "1024 点 Hann · 20 Hz 刷新")
        self.spectrum_plot = pg.PlotWidget()
        style_plot_widget(self.spectrum_plot)
        plot_item = self.spectrum_plot.getPlotItem()
        style_plot(plot_item, left="dBFS", bottom="MHz")
        self.spectrum_plot.setYRange(-110.0, 0.0, padding=0)
        self.spectrum_plot.setMenuEnabled(False)
        self.spectrum_curve = plot_item.plot(
            pen=pg.mkPen(CH2, width=1.2))
        self.spectrum_card.body_layout.addWidget(self.spectrum_plot, 1)
        caption = QHBoxLayout()
        caption.setContentsMargins(0, 0, 0, 0)
        self.spectrum_caption_left = QLabel()
        i18n.bind(
            self.spectrum_caption_left, "基带频率 (MHz) · 功率 (dBFS)")
        self.spectrum_caption_left.setProperty("role", "caption")
        self.spectrum_caption = QLabel(i18n.tr("TX 峰值 — · RMS — dBFS"))
        self.spectrum_caption.setProperty("role", "caption")
        caption.addWidget(self.spectrum_caption_left)
        caption.addStretch(1)
        caption.addWidget(self.spectrum_caption)
        self.spectrum_card.body_layout.addLayout(caption)
        self.spectrum_stats = StatStrip()
        for key, label in (
            ("frame", "帧长"),
            ("re", "数据 RE"),
            ("bits", "bits / 帧"),
            ("peak", "TX 峰值"),
            ("rms", "TX RMS"),
            ("sha", "SHA-256"),
        ):
            self.spectrum_stats.add(label, key)
        self.spectrum_card.body_layout.addWidget(self.spectrum_stats)

        # -- TX stream card -------------------------------------------------
        self.stream_card = Card("发射链路", "⇢", "主机侧送样统计")
        stream_grid = QGridLayout()
        stream_grid.setContentsMargins(0, 0, 0, 0)
        stream_grid.setSpacing(6)
        self.stream_items: Dict[str, StatItem] = {}
        for index, (key, label) in enumerate((
            ("sent", "已发送"),
            ("age", "最后发送"),
            ("stalls", "send 停顿"),
            ("restarts", "burst 重开"),
            ("retries", "启动重开"),
            ("state", "送样状态"),
        )):
            item = StatItem(label)
            self.stream_items[key] = item
            stream_grid.addWidget(item, index // 2, index % 2)
        self.stream_card.body_layout.addLayout(stream_grid)

        # -- device readback card -------------------------------------------
        self.readback_card = Card("设备回读", "⌁")
        self.readback_badge = Badge(i18n.tr("未回读"), "muted")
        self.readback_card.add_header_widget(self.readback_badge)
        self.readback_rate = KVLine("采样率")
        self.readback_tx_gain = KVLine("TX 增益")
        self.readback_rx_gain = KVLine("RX 增益")
        self.readback_device = KVLine("设备")
        for row in (self.readback_rate, self.readback_tx_gain,
                    self.readback_rx_gain, self.readback_device):
            self.readback_card.body_layout.addWidget(row)
        self.readback_hint = QLabel(i18n.tr("设备未启动（无回读）"))
        self.readback_hint.setWordWrap(True)
        self.readback_hint.setProperty("role", "caption")
        self.readback_card.body_layout.addWidget(self.readback_hint)
        self._update_readback_device()

        self.apply_button.clicked.connect(self._emit_apply)
        self.start_button.clicked.connect(self.start_requested.emit)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.refresh_devices_button.clicked.connect(self._refresh_devices)
        self.refresh_devices_button_rx.clicked.connect(self._refresh_devices)
        self.sync_header_check.toggled.connect(
            self.header_seed_spin.setEnabled)
        self.link_mode_combo.currentIndexChanged.connect(
            self._link_mode_changed)
        self.tx_rate_spin.valueChanged.connect(self._tx_rate_changed)
        self.rx_rate_spin.valueChanged.connect(self._rx_rate_changed)

    def rail_cards(self) -> list:
        """Cards normally placed in the left rail (config/device/control)."""
        return [self.config_card, self.device_card, self.control_card]

    # -- config ----------------------------------------------------------
    def _load_from_config(self, config: AppConfig) -> None:
        self.modulation_combo.setCurrentText(config.modulation)
        self.pilot_combo.setCurrentText(config.pilot_config)
        self.pilot_seed_spin.setValue(config.pilot_seed)
        self.payload_seed_spin.setValue(config.payload_seed)
        self.tx_gain_spin.setValue(config.tx_gain)
        self.rx_gain_spin.setValue(config.rx_gain)
        self.freq_spin.setValue(float(config.freq) / 1e6)
        self._load_sample_rates(
            float(config.tx_sample_rate), float(config.rx_sample_rate))
        # One-sided links normally pair with a separate generator or
        # receiver, where scheme-B acquisition is the sensible default.
        sync_header = bool(config.sync_header)
        if config.link_mode in ("tx_only", "rx_only"):
            sync_header = True
        self.sync_header_check.setChecked(sync_header)
        self.header_seed_spin.setValue(config.sync_header_seed)
        self.header_seed_spin.setEnabled(bool(config.sync_header))
        index = self.link_mode_combo.findData(config.link_mode)
        if index >= 0:
            self.link_mode_combo.blockSignals(True)
            self.link_mode_combo.setCurrentIndex(index)
            self.link_mode_combo.blockSignals(False)
        self._refresh_devices()
        self._update_device_enablement()
        self.set_running(False)

    def set_config(self, config: AppConfig) -> None:
        """Adopt a config that was just applied via rebuild()."""
        self.config = config
        self.freq_spin.setValue(float(config.freq) / 1e6)
        self._load_sample_rates(
            float(config.tx_sample_rate), float(config.rx_sample_rate))
        self.header_seed_spin.setEnabled(bool(config.sync_header))
        index = self.link_mode_combo.findData(config.link_mode)
        if index >= 0:
            self.link_mode_combo.blockSignals(True)
            self.link_mode_combo.setCurrentIndex(index)
            self.link_mode_combo.blockSignals(False)
        self._update_device_enablement()
        self._update_readback_device()

    def link_mode(self) -> str:
        return str(self.link_mode_combo.currentData() or "loopback")

    def set_link_availability(self, tx_available: bool) -> None:
        """Enable/disable the TX start/stop buttons for the current mode."""
        self._tx_available = bool(tx_available)
        self.start_button.setText(
            i18n.tr("启动 TX" if self._tx_available else "仅接收模式"))
        self.set_running(self._running)

    def _update_device_enablement(self) -> None:
        """Show only the fields the active link mode actually uses.

        One USRP is enough for loopback and the one-sided modes, so the
        device card presents a single selector there; the second selector
        only appears for an explicitly started two-device session.
        """
        mode = self.link_mode()
        two = mode == "two_device"
        rx_only = mode == "rx_only"
        tx_only = mode == "tx_only"

        self.tx_device_field.setVisible(not rx_only)
        self.rx_device_field.setVisible(two or rx_only)
        self.device_combo.setEnabled(not rx_only)
        self.rx_device_combo.setEnabled(two or rx_only)

        self.tx_rate_field.setVisible(not rx_only)
        self.tx_gain_field.setVisible(not rx_only)
        self.rx_rate_field.setVisible(not tx_only)
        self.rx_gain_field.setVisible(not tx_only)
        # Let the remaining field fill the row instead of leaving a blank
        # half-width cell where the hidden one used to be.
        if rx_only:
            self._config_grid.addWidget(self.rx_rate_field, 4, 0, 1, 2)
            self._config_grid.addWidget(self.rx_gain_field, 5, 0, 1, 2)
        elif tx_only:
            self._config_grid.addWidget(self.tx_rate_field, 4, 0, 1, 2)
            self._config_grid.addWidget(self.tx_gain_field, 5, 0, 1, 2)
        else:
            self._config_grid.addWidget(self.tx_rate_field, 4, 0)
            self._config_grid.addWidget(self.rx_rate_field, 4, 1)
            self._config_grid.addWidget(self.tx_gain_field, 5, 0)
            self._config_grid.addWidget(self.rx_gain_field, 5, 1)

        if two:
            tx_index = self.device_combo.currentIndex()
            rx_index = self.rx_device_combo.currentIndex()
            if (self.rx_device_combo.count() > 1
                    and tx_index == rx_index):
                self.rx_device_combo.setCurrentIndex(
                    (tx_index + 1) % self.rx_device_combo.count())
        elif mode == "loopback":
            # Loopback always uses the TX handle; mirror the choice for
            # clarity when the user later switches to two_device.
            self.rx_device_combo.setCurrentIndex(
                self.device_combo.currentIndex())
        self._update_rx_device_hint()
        self._update_readback_device()

    def _update_rx_device_hint(self) -> None:
        rx_only = self.link_mode() == "rx_only"
        self.rx_device_hint.setVisible(rx_only)
        if rx_only:
            self.rx_device_hint.setText(i18n.format_tr(
                "RX 天线 {antenna} · 通道 {channel} · 来自启动配置",
                antenna=self.config.rx_antenna,
                channel=self.config.channel))
            self.rx_device_hint.setStyleSheet(f"color: {MUTED};")

    def _link_mode_changed(self, _index: int) -> None:
        self._update_device_enablement()
        # Entering a one-sided mode defaults to the superframe sync
        # header (the usual case when the other side is a separate box).
        if self.link_mode() in ("tx_only", "rx_only"):
            self.sync_header_check.setChecked(True)
        self.link_mode_changed.emit(self.link_mode())

    def _tx_rate_changed(self, value: float) -> None:
        self._sync_rate_spin(self.rx_rate_spin, value)

    def _rx_rate_changed(self, value: float) -> None:
        self._sync_rate_spin(self.tx_rate_spin, value)

    @staticmethod
    def _sync_rate_spin(target: QDoubleSpinBox, value: float) -> None:
        target.blockSignals(True)
        target.setValue(value)
        target.blockSignals(False)

    def _load_sample_rates(self, tx_hz: float, rx_hz: float) -> None:
        for spin, value in (
            (self.tx_rate_spin, tx_hz),
            (self.rx_rate_spin, rx_hz),
        ):
            spin.blockSignals(True)
            spin.setValue(value / 1e6)
            spin.blockSignals(False)

    @staticmethod
    def _required_window_frames(config: AppConfig) -> int:
        """Frames needed to hold one full scheme-B superframe."""
        geometry = config.geometry
        header_len = 4 * 128 + 2 * (
            geometry.cp_length + geometry.n_fft)
        superframe_len = header_len + 16 * geometry.frame_len
        return int(np.ceil(superframe_len / geometry.frame_len))

    # -- devices ---------------------------------------------------------
    def _refresh_devices(self) -> None:
        """Repopulate both device dropdowns from automatic UHD discovery."""
        tx_previous = (
            self.device_combo.currentData()
            or self.config.effective_tx_device_args)
        rx_previous = (
            self.rx_device_combo.currentData()
            or self.config.effective_rx_device_args)

        try:
            self._devices = discover_uhd_devices()
            self._device_error = None
        except Exception as exc:
            self._devices = []
            self._device_error = str(exc)

        self._render_device_hint()
        self._populate_device_combo(
            self.device_combo, tx_previous, self._devices,
            i18n.tr("TX/环回设备"))
        self._populate_device_combo(
            self.rx_device_combo, rx_previous, self._devices,
            i18n.tr("RX 设备"))
        self._update_device_enablement()

    def _render_device_hint(self) -> None:
        """Render discovery state without running UHD discovery again."""
        if self._devices:
            count = len(self._devices)
            self.device_hint.setText(i18n.format_tr(
                "● 已发现 {n} 台 UHD 设备", n=count))
            self.device_hint.setStyleSheet(f"color: {OK};")
            self.device_card.set_note(
                i18n.format_tr("已发现 {n} 台", n=count))
        else:
            error = self._device_error
            self.device_hint.setText(
                i18n.tr_text(error) if error
                else i18n.tr("未发现 UHD 设备，请检查连接后点击“刷新”"))
            self.device_hint.setStyleSheet(f"color: {ERR};")
            self.device_card.set_note(i18n.tr("未发现设备"))

    @staticmethod
    def _populate_device_combo(
        combo: QComboBox,
        target: str,
        devices: list,
        label: str,
    ) -> None:
        combo.blockSignals(True)
        combo.clear()
        if devices:
            for device in devices:
                combo.addItem(device["label"], device["args"])
        else:
            combo.addItem(i18n.tr("（未发现 UHD 设备）"), "")

        target = str(target or "")
        index = combo.findData(target)
        if index < 0 and target:
            combo.addItem(i18n.format_tr(
                "{label}当前选择：{target}", label=label, target=target),
                target)
            index = combo.count() - 1
        if index < 0:
            index = 0
        combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _update_readback_device(self) -> None:
        args = (
            self.device_combo.currentData()
            if self.device_combo.count() else "")
        text = str(args or "").strip() or i18n.tr("首个可用设备")
        # Device args are comma-joined key=value pairs with no spaces; add
        # one after each comma so the fixed-width rail can wrap them.
        display = text.replace(",", ", ")
        self.readback_device.value_label.setToolTip(text)
        self.readback_device.set_value(display)

    # -- apply -----------------------------------------------------------
    def _emit_apply(self) -> None:
        self.apply_requested.emit(self.updates())

    def updates(self) -> Dict[str, object]:
        sync_header = bool(self.sync_header_check.isChecked())
        mode = self.link_mode()
        tx_device = str(self.device_combo.currentData() or "")
        rx_device = str(self.rx_device_combo.currentData() or "")
        if mode == "two_device":
            # Explicit per-side args: do not let device_args mask a missing
            # RX selection during AppConfig validation.
            device_args = ""
            tx_device_args = tx_device
            rx_device_args = rx_device
        elif mode == "rx_only":
            device_args = rx_device
            tx_device_args = ""
            rx_device_args = ""
        else:
            device_args = tx_device
            tx_device_args = ""
            rx_device_args = ""

        tx_rate_hz = float(self.tx_rate_spin.value()) * 1e6
        rx_rate_hz = float(self.rx_rate_spin.value()) * 1e6
        updates: Dict[str, object] = {
            "modulation": self.modulation_combo.currentText(),
            "pilot_config": self.pilot_combo.currentText(),
            "pilot_seed": int(self.pilot_seed_spin.value()),
            "payload_seed": int(self.payload_seed_spin.value()),
            "link_mode": mode,
            "device_args": device_args,
            "tx_device_args": tx_device_args,
            "rx_device_args": rx_device_args,
            "tx_sample_rate": tx_rate_hz,
            # Always auto: the TX source reads the DAC rate UHD actually
            # applied and resamples to it.
            "tx_hardware_rate": 0.0,
            "rx_sample_rate": rx_rate_hz,
            # The synchroniser works on RX samples, so its geometry fs must
            # follow the RX rate (OFDMGeometry is frozen -> replace()).
            "geometry": replace(self.config.geometry, fs=rx_rate_hz),
            "freq": float(self.freq_spin.value()) * 1e6,
            "tx_gain": float(self.tx_gain_spin.value()),
            "rx_gain": float(self.rx_gain_spin.value()),
            "sync_header": sync_header,
        }
        if sync_header:
            updates["sync_header_seed"] = int(self.header_seed_spin.value())
            # AppConfig validates the window before the processor sees it, so
            # the superframe-sized window must be applied in the same update.
            updates["process_window_frames"] = max(
                int(self.config.process_window_frames),
                self._required_window_frames(self.config),
            )
        return updates

    # -- spectrum --------------------------------------------------------
    def set_reference(self, sequence: TxSequence) -> None:
        """Refresh the pre-DAC spectrogram source and show its first row."""
        self._sequence = sequence
        waveform = np.asarray(
            sequence.frame_waveform(0), dtype=np.complex64).ravel()
        self._frame_len = int(waveform.size)
        self._tx_rate = float(
            self.config.tx_sample_rate or sequence.geometry.fs)
        repeats = int(np.ceil(
            (self._frame_len + self.TX_NFFT) / self._frame_len)) + 1
        self._waveform_buffer = np.tile(waveform, max(repeats, 2))
        self._tx_phase = 0
        self._tx_freqs_mhz = None
        self._update_tx_spectrum()

    def advance_spectrum(self) -> None:
        """Move the pre-DAC analysis window by one hop and redraw.

        The transmitted waveform is periodic, but an FFT window moving in
        ``TX_HOP`` steps crosses CP/symbol boundaries and therefore produces
        a live-looking pre-DAC spectrum, matching the reference TX tool.
        """
        if self._waveform_buffer is None or self._frame_len <= 0:
            return
        self._tx_phase = (self._tx_phase + self.TX_HOP) % self._frame_len
        self._update_tx_spectrum()

    def _update_tx_spectrum(self) -> None:
        if self._waveform_buffer is None:
            return
        chunk = self._waveform_buffer[
            self._tx_phase:self._tx_phase + self.TX_NFFT]
        offsets, power = compute_spectrum(
            chunk,
            nfft=self.TX_NFFT,
            rate=self._tx_rate,
            window="hann",
        )
        if self._tx_freqs_mhz is None:
            self._tx_freqs_mhz = offsets / 1e6
            self.spectrum_plot.setXRange(
                float(self._tx_freqs_mhz[0]),
                float(self._tx_freqs_mhz[-1]), padding=0)
        self.spectrum_curve.setData(self._tx_freqs_mhz, power)

    # -- state -----------------------------------------------------------
    def set_running(self, running: bool) -> None:
        self._running = bool(running)
        available = self._tx_available
        self.start_button.setEnabled(available and not running)
        self.stop_button.setEnabled(available and running)
        self.control_note = (
            "TX 运行中" if running else "已停止")
        self.control_card.set_note(i18n.tr(self.control_note))

    def set_summary(self, summary: Dict[str, object]) -> None:
        self._last_summary = dict(summary)
        header = ""
        if summary.get("sync_header"):
            header = i18n.tr("  ·  超帧同步头")
        running = bool(summary.get("running"))
        modulation = str(summary.get("modulation", "—"))
        pilot = str(summary.get("pilot_config", "—"))
        self.info_label.setText(i18n.format_tr(
            "{modulation}/{pilot}{header}  ·  {state}",
            modulation=modulation, pilot=pilot, header=header,
            state=i18n.tr("运行中" if running else "已停止")))
        self.config_card.set_note(
            i18n.format_tr("{modulation} · {pilot}",
                           modulation=modulation, pilot=pilot))

        try:
            frame_len = int(summary.get("frame_len", 0))
            data_re = int(summary.get("n_data_re", 0))
            bits = int(summary.get("bits_per_frame", 0))
            peak = float(summary.get("tx_peak", 0.0))
            rms = float(summary.get("tx_rms_dbfs", 0.0))
        except (TypeError, ValueError):
            return
        sha = str(summary.get("sha256", ""))
        self.spectrum_stats.set("frame", f"{frame_len:,}")
        self.spectrum_stats.set("re", f"{data_re:,}")
        self.spectrum_stats.set("bits", f"{bits:,}")
        self.spectrum_stats.set("peak", f"{peak:.3f}")
        self.spectrum_stats.set("rms", f"{rms:.1f}")
        self.spectrum_stats.set("sha", f"{sha[:8]}…" if sha else "—")
        self.spectrum_caption.setText(i18n.format_tr(
            "TX 峰值 {peak:.3f} · RMS {rms:.1f} dBFS",
            peak=peak, rms=rms))

    # -- readback --------------------------------------------------------
    @staticmethod
    def _format_rate_hz(value: object) -> str:
        if value is None:
            return "—"
        return f"{float(value) / 1e6:.6f}"

    @staticmethod
    def _format_gain_db(value: object) -> str:
        if value is None:
            return "—"
        return f"{float(value):.1f}"

    @classmethod
    def _readback_pair(
        cls, report: Dict[str, object], key: str, formatter
    ) -> str:
        actual = formatter(report.get(key))
        requested = formatter(report.get(f"{key}_requested"))
        return i18n.format_tr(
            "实际 {actual} / 请求 {requested}",
            actual=actual, requested=requested)

    def set_effective(self, report: Optional[Dict[str, object]]) -> None:
        """Show requested vs UHD-readback rates and gains.

        ``report`` comes from ``Controller.effective_report``.  Missing
        readback means the endpoint is absent or the device never started,
        so the request must not be presented as the value in effect.
        """
        self._last_report = dict(report) if report else {}
        if not report:
            self._clear_readback()
            return

        mismatches = [
            str(item) for item in (report.get("mismatches") or [])]

        if not report.get("readback"):
            color = MUTED
            badge = (i18n.tr("未回读"), "muted")
        elif not report.get("running"):
            color = MUTED
            badge = (i18n.tr("已停止"), "muted")
        elif mismatches:
            color = ERR
            badge = (i18n.tr("差异"), "err")
        else:
            color = OK
            badge = (i18n.tr("一致"), "ok")

        self._update_readback(report, badge, color, mismatches)

    def _clear_readback(self) -> None:
        self.readback_badge.set_state(i18n.tr("未回读"), "muted")
        self.readback_rate.set_value("—")
        mode = self.link_mode()
        self.readback_tx_gain.setVisible(mode != "rx_only")
        self.readback_rx_gain.setVisible(mode != "tx_only")
        self.readback_tx_gain.set_value("—")
        self.readback_rx_gain.set_value("—")
        self._update_readback_device()
        self.readback_hint.setText(i18n.tr("设备未启动（无回读）"))
        self.readback_hint.setStyleSheet(f"color: {MUTED};")
        for key, text in (
            ("sent", "—"), ("age", "—"), ("stalls", "—"),
            ("restarts", "—"), ("retries", "—"),
            ("state", i18n.tr("未启动")),
        ):
            self.stream_items[key].set_value(text, small=True)

    def _update_readback(
        self,
        report: Dict[str, object],
        badge: tuple,
        color: str,
        mismatches: list,
    ) -> None:
        self.readback_badge.set_state(*badge)
        parts = []
        if bool(report.get("tx_active", True)) and \
                report.get("tx_rate") is not None:
            rate_text = self._format_rate_hz(report.get("tx_rate"))
            if report.get("tx_resample_active"):
                ratio = report.get("tx_resample_ratio")
                if ratio is not None:
                    rate_text += i18n.format_tr(
                        "（重采样 ×{ratio:.6f}）", ratio=float(ratio))
            parts.append(f"TX {rate_text} Msps")
        if bool(report.get("rx_active", True)) and \
                report.get("rx_rate") is not None:
            parts.append(
                f"RX {self._format_rate_hz(report.get('rx_rate'))} Msps")
        self.readback_rate.set_value(" · ".join(parts) if parts else "—")
        mode = self.link_mode()
        self.readback_tx_gain.setVisible(mode != "rx_only")
        self.readback_rx_gain.setVisible(mode != "tx_only")
        self.readback_tx_gain.set_value(i18n.format_tr(
            "{gain} / 请求 {requested} dB",
            gain=self._format_gain_db(report.get("tx_gain")),
            requested=self._format_gain_db(
                report.get("tx_gain_requested"))))
        self.readback_rx_gain.set_value(i18n.format_tr(
            "{gain} / 请求 {requested} dB",
            gain=self._format_gain_db(report.get("rx_gain")),
            requested=self._format_gain_db(
                report.get("rx_gain_requested"))))
        self._update_readback_device()
        if mismatches:
            separator = ", " if i18n.language() == "en" else "、"
            hint = i18n.tr("设备实际值异于请求：") + separator.join(
                i18n.tr(item) for item in mismatches)
        elif report.get("running"):
            hint = i18n.tr("与实际硬件一致，无需重新应用。")
        else:
            hint = i18n.tr("设备已停止，以下为上次回读。")
        self.readback_hint.setText(hint)
        self.readback_hint.setStyleSheet(f"color: {color};")

        sent = report.get("tx_samples_sent")
        if sent is None:
            for key, text in (
                ("sent", "—"), ("age", "—"), ("stalls", "—"),
                ("restarts", "—"), ("retries", "—"),
                ("state", i18n.tr("未启动")),
            ):
                self.stream_items[key].set_value(text, small=True)
            return
        stalls = int(report.get("tx_send_stalls") or 0)
        restarts = int(report.get("tx_burst_restarts") or 0)
        retries = int(report.get("startup_retries") or 0)
        age = report.get("tx_last_send_age_s")
        self.stream_items["sent"].set_value(f"{int(sent):,}")
        self.stream_items["age"].set_value(
            "—" if age is None else f"{float(age):.2f} s")
        self.stream_items["stalls"].set_value(str(stalls), color=OK)
        self.stream_items["restarts"].set_value(str(restarts), color=OK)
        self.stream_items["retries"].set_value(str(retries), color=OK)
        healthy = stalls == 0 and restarts == 0
        self.stream_items["state"].set_value(
            i18n.tr("● 正常" if healthy else "● 关注"),
            color=OK if healthy else WARN)

    @staticmethod
    def _format_tx_stream(report: Dict[str, object]) -> str:
        """Summarise host-side TX progress (only once TX has fed frames).

        A silent receiver is often not a receiver problem: if ``已发送``
        stops growing and ``最后发送`` keeps climbing, the burst never left
        the host, so no RF diagnostic at RX will ever explain it.
        """
        if report.get("tx_samples_sent") is None:
            return ""
        sent = int(report.get("tx_samples_sent") or 0)
        stalls = int(report.get("tx_send_stalls") or 0)
        restarts = int(report.get("tx_burst_restarts") or 0)
        age = report.get("tx_last_send_age_s")
        age_text = "—" if age is None else f"{float(age):.2f} s"
        text = i18n.format_tr(
            "TX 流: 已发送 {sent}, send 停顿 {stalls}, "
            "burst 重开 {restarts}, 最后发送 {age} 前",
            sent=sent, stalls=stalls, restarts=restarts, age=age_text)
        retries = int(report.get("startup_retries") or 0)
        if retries:
            text += i18n.format_tr(", 启动重开 {retries}", retries=retries)
        return text

    def set_error(self, message: str) -> None:
        self._last_error = message
        self.info_label.setText(
            i18n.format_tr("错误: {message}", message=message))
        self.info_label.setStyleSheet(f"color: {ERR};")

    # -- language --------------------------------------------------------
    def _retranslate_link_modes(self) -> None:
        current = self.link_mode_combo.currentData()
        self.link_mode_combo.blockSignals(True)
        self.link_mode_combo.clear()
        for mode in self._link_modes:
            self.link_mode_combo.addItem(
                i18n.tr(_LINK_MODE_LABELS[mode]), mode)
        index = self.link_mode_combo.findData(current)
        self.link_mode_combo.setCurrentIndex(index if index >= 0 else 0)
        self.link_mode_combo.blockSignals(False)

    def retranslate(self) -> None:
        """Re-render static combo text and cached state in the new language."""
        self._retranslate_link_modes()
        self._render_device_hint()
        self._populate_device_combo(
            self.device_combo, self.device_combo.currentData(),
            self._devices, i18n.tr("TX/环回设备"))
        self._populate_device_combo(
            self.rx_device_combo, self.rx_device_combo.currentData(),
            self._devices, i18n.tr("RX 设备"))
        self._update_rx_device_hint()
        self._update_readback_device()
        self.set_link_availability(self._tx_available)
        self.set_effective(self._last_report)
        if self._last_error is not None:
            self.set_error(self._last_error)
        elif self._last_summary is not None:
            self.set_summary(self._last_summary)
        else:
            self.info_label.setText(i18n.tr("尚未启动"))
            self.info_label.setStyleSheet("")
            self.spectrum_caption.setText(
                i18n.tr("TX 峰值 — · RMS — dBFS"))

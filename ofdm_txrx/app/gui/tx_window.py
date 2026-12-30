"""TX-only window: reference controls, start/stop and the pre-DAC spectrum."""

from __future__ import annotations

import sys
from typing import Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
)

from ofdm_txrx.app.config import AppConfig
from ofdm_txrx.app.controller import Controller
from ofdm_txrx.app.gui import i18n
from ofdm_txrx.app.gui.shell import (
    RIGHT_RAIL_WIDTH,
    make_column,
    make_page,
    make_rail,
    make_shell,
)
from ofdm_txrx.app.gui.theme import (
    BLANK_TITLE,
    LogCard,
    NavBar,
    apply_theme,
)
from ofdm_txrx.app.gui.tx_panel import TxPanel


class TxWindow(QMainWindow):
    """Three-column transmitter window (no RX chain is built)."""

    def __init__(self, controller: Controller) -> None:
        super().__init__()
        apply_theme()
        self.controller = controller
        self._last_error: Optional[str] = None

        self.setWindowTitle(BLANK_TITLE)
        self.resize(1280, 800)
        self.setMinimumSize(1080, 720)

        self.tx_panel = TxPanel(controller.config)
        # This window is the TX-only entry point; the topology is fixed, so
        # hide the selector entirely instead of showing a disabled control.
        self.tx_panel.link_mode_field.hide()
        self.log_card = LogCard()
        self._build_layout()

        self.tx_panel.apply_requested.connect(self._apply)
        self.tx_panel.start_requested.connect(self._start_tx)
        self.tx_panel.stop_requested.connect(self._stop_tx)

        self.tx_panel.set_summary(self.controller.reference_summary())
        self.tx_panel.set_reference(self.controller.sequence)
        self.tx_panel.set_effective(self.controller.effective_report())
        self.tx_panel.set_link_availability(True)
        self._log_startup()
        self._update_nav()

        i18n.changed.connect(self._on_language_changed)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._poll_status)
        self._status_timer.start(500)

        self._spectrum_timer = QTimer(self)
        self._spectrum_timer.timeout.connect(self._poll_spectrum)
        self._spectrum_timer.start(50)

    # -- construction ----------------------------------------------------
    def _build_layout(self) -> None:
        self.nav = NavBar("OFDM 仅发送")
        self.nav.add_language_toggle()
        self.tx_pill = self.nav.add_pill("TX", "已停止", key="tx")
        self.frame_pill = self.nav.add_pill("帧长", "—", key="frame")
        self.sha_pill = self.nav.add_pill("sha", "—", key="sha")

        self.tx_panel.spectrum_card.setMinimumHeight(280)
        self.tx_panel.stream_card.setMinimumHeight(140)
        self.log_card.setMinimumHeight(170)

        left = make_rail(
            self.tx_panel.rail_cards(), stretch_last=False, brand=True)
        centre = make_column(
            [self.tx_panel.spectrum_card, self.tx_panel.stream_card],
            stretches=[1, 0])
        right = make_rail(
            [self.tx_panel.readback_card, self.log_card],
            width=RIGHT_RAIL_WIDTH)
        self.setCentralWidget(
            make_page(self.nav, make_shell(left, centre, right)))

    # -- log -------------------------------------------------------------
    def _log(self, text: str, level: str = "info",
             tag: str = "") -> None:
        self.log_card.append(text, level, tag)

    def _log_startup(self) -> None:
        config = self.controller.config
        sequence = self.controller.sequence
        self._log(
            i18n.format_tr(
                "参考帧重建 · {modulation} / {pilot}",
                modulation=sequence.modulation,
                pilot=sequence.pilot_config), tag="[CFG]")
        self._log(
            i18n.format_tr(
                "{freq:.3f} MHz · {rate:.3f} Msps · {gain:g} dB",
                freq=float(config.freq) / 1e6,
                rate=float(config.tx_sample_rate) / 1e6,
                gain=config.tx_gain), tag="[CFG]")
        self._log(i18n.tr("仅发送模式启动"), tag="[SYS]")

    # -- actions ---------------------------------------------------------
    def _apply(self, updates: dict) -> None:
        self.tx_panel.apply_button.setEnabled(False)
        self.tx_panel.info_label.setText(i18n.tr("正在应用并重建…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        error: Optional[Exception] = None
        try:
            self.controller.rebuild(**updates)
        except Exception as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
            self.tx_panel.apply_button.setEnabled(True)

        if error is not None:
            self.tx_panel.set_config(self.controller.config)
            self.tx_panel.set_error(str(error))
            self.tx_panel.set_effective(self.controller.effective_report())
            self._log(
                i18n.format_tr("应用失败: {error}", error=error),
                "err", "[CFG]")
            QMessageBox.critical(
                self, i18n.tr("配置错误"), str(error))
            return
        self._last_error = None
        self.tx_panel.set_config(self.controller.config)
        self.tx_panel.set_effective(self.controller.effective_report())
        self.tx_panel.set_summary(self.controller.reference_summary())
        self.tx_panel.set_reference(self.controller.sequence)
        self.tx_panel.set_running(self.controller.tx_running)
        summary = self.controller.reference_summary()
        self._log(
            i18n.format_tr(
                "应用并重建完成：{modulation} / {pilot}",
                modulation=summary["modulation"],
                pilot=summary["pilot_config"]), tag="[CFG]")
        self._update_nav()

    def _start_tx(self) -> None:
        try:
            self.controller.start_tx_source()
        except Exception as exc:
            self.tx_panel.set_error(str(exc))
            self._log(
                i18n.format_tr("启动失败: {error}", error=exc),
                "err", "[TX]")
            QMessageBox.critical(
                self, i18n.tr("TX 启动失败"), str(exc))
            return
        self.tx_panel.set_summary(self.controller.reference_summary())
        self.tx_panel.set_running(self.controller.tx_running)
        self._log(
            i18n.format_tr(
                "source started · 帧长 {frame_len}",
                frame_len=self.controller.geometry.frame_len), tag="[TX]")
        self._update_nav()

    def _stop_tx(self) -> None:
        self.controller.stop_tx_source()
        self.tx_panel.set_summary(self.controller.reference_summary())
        self.tx_panel.set_running(self.controller.tx_running)
        self._log("source stopped", tag="[TX]")
        self._update_nav()

    # -- language --------------------------------------------------------
    def _on_language_changed(self, _lang: str) -> None:
        self._retranslate()

    def _retranslate(self) -> None:
        self.tx_panel.retranslate()
        self._update_nav()

    # -- status ----------------------------------------------------------
    def _update_nav(self) -> None:
        running = bool(self.controller.tx_running)
        self.tx_pill.set_value(
            i18n.tr("运行中" if running else "已停止"),
            "ok" if running else "")
        summary = self.controller.reference_summary()
        frame_len = summary.get("frame_len")
        if frame_len:
            self.frame_pill.set_value(f"{int(frame_len):,}")
        sha = str(summary.get("sha256") or "")
        self.sha_pill.set_value(sha[:8] if sha else "—")

    def _poll_status(self) -> None:
        self.tx_panel.set_effective(self.controller.effective_report())
        error = self.controller.source_error
        if error:
            if error != self._last_error:
                self._last_error = error
                self.tx_panel.set_error(error)
                self._log(error, "err", "[UHD]")
                self.controller.stop_source()
                self.tx_panel.set_running(False)
                self._update_nav()
            return
        self._last_error = None
        summary = self.controller.reference_summary()
        summary["running"] = self.controller.tx_running
        self.tx_panel.set_summary(summary)

    def _poll_spectrum(self) -> None:
        if self.controller.tx_running:
            self.tx_panel.advance_spectrum()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._status_timer.stop()
        self._spectrum_timer.stop()
        self.controller.stop_source()
        super().closeEvent(event)


def run_gui(config: AppConfig) -> int:
    import pyqtgraph as pg

    pg.setConfigOptions(antialias=False)
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    i18n.initialize()
    controller = Controller(config)
    window = TxWindow(controller)
    window.show()
    return int(app.exec_())

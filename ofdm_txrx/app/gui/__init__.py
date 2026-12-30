"""PyQt5 user interface; the window is chosen by the link topology.

Importing this package is cheap (no Qt panels); :func:`run_gui` imports only
the window the current link mode needs, so a TX-only build never touches the
RX panels and vice versa.
"""

from __future__ import annotations

from ofdm_txrx.app.config import AppConfig


def run_gui(config: AppConfig) -> int:
    """Open the window for ``config.link_mode`` and run the Qt event loop."""
    if config.needs_tx and config.needs_rx:
        from ofdm_txrx.app.gui.main_window import run_gui as _run
    elif config.needs_tx:
        from ofdm_txrx.app.gui.tx_window import run_gui as _run
    else:
        from ofdm_txrx.app.gui.rx_window import run_gui as _run
    return _run(config)

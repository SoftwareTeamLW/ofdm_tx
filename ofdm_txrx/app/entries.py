"""Console entry points (``ofdm-tx`` / ``ofdm-rx`` / ``ofdm-txrx``)."""

from __future__ import annotations

from typing import Optional, Sequence

from ofdm_txrx.app.main import main as _main


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Full TX/RX application (loopback / two-device / one-sided)."""
    return _main(argv)


def tx_main(argv: Optional[Sequence[str]] = None) -> int:
    """Transmit-only application (GUI unless ``--no-gui``)."""
    return _main(argv, profile="tx")


def rx_main(argv: Optional[Sequence[str]] = None) -> int:
    """Receive-only application (GUI unless ``--no-gui``)."""
    return _main(argv, profile="rx")

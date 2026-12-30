"""Repository paths used to locate bundled models and checkpoints."""

from pathlib import Path

#: ``ofdm_txrx/`` package directory.
PACKAGE_ROOT = Path(__file__).resolve().parent.parent
#: Repository root (source checkout or exported tree).
PROJECT_ROOT = PACKAGE_ROOT.parent
#: Compatibility alias used by the model-locating code.
DEEPRX_ROOT = PROJECT_ROOT

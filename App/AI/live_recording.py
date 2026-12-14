"""Locate a live recording's data and its past calibration without guessing references."""
from pathlib import Path
from App.AI import calibration_store


def source_database(metadata, default, override=None):
    return Path(override or metadata.get('args', {}).get('db') or default)


def initial_state(metadata, phases):
    # A calibration phase in the recording must be replayed causally, never skipped
    # by loading the final fitted state from the end of that same recording.
    if any(not phase[3] for phase in phases):
        return None
    state = metadata.get('commissioning')
    if not state:
        raise ValueError('kayıtta başlangıç kalibrasyonu yok; güncel dosyadan tahmin edilmez')
    return calibration_store.validate(dict(state=state))['state']

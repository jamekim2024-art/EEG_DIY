import numpy as np

from backend.app.signal_processing.band_settings import get_enabled_bands, set_enabled_bands
from backend.app.signal_processing.band_power import calculate_band_powers
from backend.app.signal_processing.filters import preprocess_signal
from backend.app.signal_processing.psd import calculate_psd


def test_relative_power_only_enabled_bands():
    set_enabled_bands(["alpha", "beta"])
    t = np.arange(0, 4, 1 / 500)
    x = np.sin(2 * np.pi * 10 * t) + np.sin(2 * np.pi * 20 * t)
    y = preprocess_signal(x, realtime=False)
    freqs, psd = calculate_psd(y)
    bands = calculate_band_powers(freqs, psd)
    assert bands["delta"]["relative"] == 0.0
    assert bands["alpha"]["relative"] > 0
    assert bands["beta"]["relative"] > 0
    set_enabled_bands(["delta", "theta", "alpha", "beta", "gamma"])


def test_at_least_one_band_required():
    try:
        set_enabled_bands([])
        assert False, "expected ValueError"
    except ValueError:
        pass
    assert len(get_enabled_bands()) >= 1
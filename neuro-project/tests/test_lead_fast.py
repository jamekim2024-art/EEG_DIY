from types import SimpleNamespace

from backend.app.acquisition.parser import Sample
from backend.app.acquisition.sample_buffer import SampleBuffer
from backend.app.service import NeuroRuntime


def test_effective_lead_off_uses_recent_samples_not_long_majority():
    rt = NeuroRuntime()
    rt.source = SimpleNamespace(stats=SimpleNamespace(status_seen=True, lead_off_reported=True), connected=True)
    buf = SampleBuffer()
    for i in range(30):
        buf.append(
            Sample(timestamp_device_us=i * 2000, raw_adc=800, voltage=1.6, lead_off=False)
        )
    rt.buffer = buf
    assert not rt._effective_lead_off()


def test_effective_lead_off_tracks_short_lead_off_burst():
    rt = NeuroRuntime()
    rt.source = SimpleNamespace(stats=SimpleNamespace(status_seen=True, lead_off_reported=False), connected=True)
    buf = SampleBuffer()
    for i in range(10):
        buf.append(Sample(timestamp_device_us=i * 2000, raw_adc=800, voltage=1.6, lead_off=False))
    for i in range(10, 35):
        buf.append(Sample(timestamp_device_us=i * 2000, raw_adc=800, voltage=1.6, lead_off=True))
    rt.buffer = buf
    assert rt._effective_lead_off()
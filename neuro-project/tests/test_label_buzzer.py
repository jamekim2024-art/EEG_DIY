from backend.app.label_buzzer import should_pulse_label_buzzer


def test_label_cue_from_eyes_closed():
    assert should_pulse_label_buzzer("EYES_CLOSED", "BLINK")
    assert should_pulse_label_buzzer("EYES_CLOSED", "EYES_OPEN")


def test_no_cue_other_transitions():
    assert not should_pulse_label_buzzer("EYES_OPEN", "BLINK")
    assert not should_pulse_label_buzzer("REST", "EYES_CLOSED")
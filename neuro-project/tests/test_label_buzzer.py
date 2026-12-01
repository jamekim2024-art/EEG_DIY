from backend.app.label_buzzer import experiment_phase_beeps, should_pulse_label_buzzer


def test_label_cue_when_leaving_eyes_closed():
    assert should_pulse_label_buzzer("EYES_CLOSED", "BLINK")
    assert should_pulse_label_buzzer("EYES_CLOSED", "EYES_OPEN")
    assert should_pulse_label_buzzer("EYES_CLOSED", "REST")
    assert should_pulse_label_buzzer("EYES_CLOSED", "")


def test_no_cue_other_transitions():
    assert not should_pulse_label_buzzer("EYES_OPEN", "BLINK")
    assert not should_pulse_label_buzzer("REST", "EYES_CLOSED")
    assert not should_pulse_label_buzzer("EYES_CLOSED", "EYES_CLOSED")


def test_experiment_phase_beep_patterns():
    assert experiment_phase_beeps("baseline") == 0
    assert experiment_phase_beeps("stimulus") == 1
    assert experiment_phase_beeps("recovery") == 2
    assert experiment_phase_beeps("done") == 3

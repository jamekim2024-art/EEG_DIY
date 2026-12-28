"""CLI for serial acquisition (Milestone 1)."""

from __future__ import annotations

import argparse
import signal
import sys
import time

from backend.app.config import config
from backend.app.service import runtime


def main() -> None:
    parser = argparse.ArgumentParser(description="Neuro serial acquisition CLI")
    parser.add_argument("--port", default=config.serial_port)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--participant", help="participant code such as P01 (required with --record)")
    parser.add_argument("--test-mode", action="store_true", help="allow recording the test wave or demo signal")
    parser.add_argument("--seconds", type=float, default=10.0)
    args = parser.parse_args()
    if args.record and not args.participant:
        parser.error("--record needs --participant, for example --participant P01")

    if args.demo:
        runtime.connect_demo("alpha")
        print("# SIMULATION MODE")
    else:
        runtime.connect_serial(args.port)
        print(f"# Connected to {args.port}")

    if args.record:
        # The firmware needs a moment to report which signal it is sending.
        deadline = time.time() + 15
        while not args.test_mode and runtime.recording_block_reason() and time.time() < deadline:
            time.sleep(0.2)
        try:
            meta = runtime.start_recording(args.participant, "cli", test_mode=args.test_mode)
        except ValueError as exc:
            runtime.disconnect()
            sys.exit(f"# {exc}")
        print(f"# Recording session {meta.session_id}")

    stop = False

    def _sig(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _sig)
    t0 = time.time()
    while not stop and (time.time() - t0) < args.seconds:
        st = runtime.get_status()
        print(
            f"# rate={st['effective_hz']:.1f}Hz samples={st['received_samples']} "
            f"lead={st['lead_status']} source={st['signal_source']}"
        )
        time.sleep(1.0)

    if args.record:
        runtime.recording.stop()
        if runtime.recording_alert:
            print(f"# {runtime.recording_alert}")
    runtime.disconnect()


if __name__ == "__main__":
    main()

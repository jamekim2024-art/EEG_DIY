#!/usr/bin/env python3
"""Regenerate EEG_Wiring_Guide.pdf from EEG_Hardware_Cursor.md + EEG_Circuit.png."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "EEG_Hardware_Cursor.md"
IMG = ROOT / "EEG_Circuit.png"
OUT = ROOT / "EEG_Wiring_Guide.pdf"

BUZZER_LINES = [
    "Buzzer (active type, NPN low-side on GPIO26)",
    "- GPIO26 -> 1 kOhm -> NPN base; 10 kOhm base to GND",
    "- NPN emitter GND; collector to buzzer negative",
    "- Buzzer positive to supply matching module rating",
    "- No flyback diode (not used with active buzzer)",
]


def main() -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(text="EEG / biosignal wiring guide (revision 1)")
    pdf.ln(10)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(
        pdf.epw,
        5,
        "Bench / synthetic testing only. Contract: EEG_Hardware_Cursor.md. "
        "Full netlist in repo markdown; diagram on next page.",
    )
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(text="Buzzer wiring")
    pdf.ln(6)
    pdf.set_font("Helvetica", "", 10)
    w = pdf.epw
    for line in BUZZER_LINES:
        pdf.multi_cell(w, 5, line)

    in_table = False
    for raw in MD.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## Wiring netlist"):
            in_table = True
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(text="Wiring netlist")
            pdf.ln(6)
            continue
        if in_table and line.startswith("## "):
            break
        if not in_table:
            continue
        if line.startswith("|") and "---" not in line:
            pdf.set_font("Courier", "", 7)
            text = line.replace("|", " ").strip()
            text = text.encode("ascii", "replace").decode("ascii")
            pdf.multi_cell(pdf.epw, 3.5, text[:110])

    if IMG.exists():
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(text="Block diagram")
        pdf.ln(4)
        pdf.image(str(IMG), x=4, w=202)

    pdf.output(str(OUT))
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
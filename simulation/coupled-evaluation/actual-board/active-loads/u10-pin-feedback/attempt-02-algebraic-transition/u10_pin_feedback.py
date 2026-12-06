"""Experimental pin-aware extension of TI's U10 model, kept out of accepted runs.

The manufacturer's model mirrors output current into ILIM but calculates its
limit from a fixed parameter. Infer the connected resistance from that solved
mirror current and pin voltage. All external R80/R81/Q3 connections remain.
This is an authored extension, not a vendor-approved model or silicon proof.
"""
import difflib
import hashlib
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "u10-pin-feedback"


def build():
    OUT.mkdir(exist_ok=True)
    source = HERE / "reference-review/U10-table-port.lib"
    original = source.read_text()
    text = original
    text, n = re.subn(
        r"^V_U1_V4[^\n]+$",
        """* Pin-feedback extension: V(I_SENSE) is output amperes, K is the
* manufacturer's mirror scale. V(ILIM)*K/I is the connected resistance.
* Below 1uA, use RLIM only for initialization; limit is >=50mA in this range.
* The modeled resistor range is 624..20500 ohm; open/short ILIM are unsupported.
* This range includes the actual 19100 || (1210 + Q3) network.
B_U1_RLIM_PIN U1_RLIM_VAL 0 V={IF(ABS(V(U1_I_SENSE))>1u,MAX(624,MIN(20500,V(ILIM,GND)*V(U1_N16204226)/IF(ABS(V(U1_I_SENSE))>1u,V(U1_I_SENSE),1u))),RLIM)}""",
        text, flags=re.M,
    )
    assert n == 1
    # E20's sparse 2020 table predicts 84.6mA for fitted 19.1k. Use Rev B
    # section 9.3.3 nominal equation (R in kohm, I in amps), not that table.
    text, n = re.subn(
        r"^Btp_e_u1_e20_value[^\n]+$",
        "Btp_e_u1_e20_value tp_e_u1_e20_value 0 V={1.18*POW(MAX(624,MIN(20500,V(U1_RLIM_VAL)))/1000,-1.072)}",
        text, flags=re.M,
    )
    assert n == 1
    dst = OUT / "TPS22950-pin-feedback.lib"
    dst.write_text(text)
    (OUT / "pin-feedback.patch").write_text("".join(difflib.unified_diff(
        original.splitlines(True), text.splitlines(True),
        fromfile=str(source), tofile=str(dst))))
    (OUT / "provenance.json").write_text(json.dumps({
        "status": "experimental; not promoted to accepted integration",
        "parent_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "candidate_sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps22950.pdf",
        "equation": "section 9.3.3: I_limit_A = 1.18 * R_kohm ** -1.072",
        "known_limits": ["No thermal behavior", "ILIM open/short not supported",
                         "Below 1uA, resistance inference uses initialization parameter",
                         "Manufacturer reverse/turn-on internals remain; need regression"],
    }, indent=2) + "\n")
    return dst


if __name__ == "__main__":
    print(build())

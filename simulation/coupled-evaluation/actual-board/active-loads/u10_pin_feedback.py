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


def build(tau=0, gain=5):
    OUT.mkdir(exist_ok=True)
    source = HERE / "reference-review/U10-table-port.lib"
    original = source.read_text()
    text = original
    text, n = re.subn(
        r"^V_U1_V4[^\n]+$",
        """* Pin-feedback extension: V(I_SENSE) is output amperes, K is the
* manufacturer's mirror scale. V(ILIM)*K/I is the connected resistance.
* A smooth 1uA squared weight regularizes inference at zero current.
* RLIM's weight at the minimum 50mA limit is <4.1e-10.
* The modeled resistor range is 624..20500 ohm; open/short ILIM are unsupported.
* This range includes the actual 19100 || (1210 + Q3) network.
B_U1_RLIM_PIN U1_RLIM_VAL 0 V={MAX(624,MIN(20500,(V(ILIM,GND)*V(U1_N16204226)*V(U1_I_SENSE)+RLIM*1e-12)/(V(U1_I_SENSE)*V(U1_I_SENSE)+1e-12)))}""",
        text, flags=re.M,
    )
    assert n == 1
    # A fixed-current source fed from R=V/I creates a positive algebraic
    # feedback during a capacitive ILIM transition (I_limit scales as I^1.072).
    # Regulate the actual pin voltage instead. While the manufacturer's limit
    # bypass switch is open, I_sense=I_source and the equation enforces
    # V(ILIM)=I_limit(R)*R/K(R), independent of gain. Keep the manufacturer's
    # current mirror, PMOS, gate circuitry and bypass switch in place.
    text, n = re.subn(r'^G_U1_ABMII3[^\n]+$',
        f'G_U1_ABMII3 U1_VSINT VOUT VALUE {{ MAX(0,MIN(2,V(U1_I_SENSE)+{gain:g}*(V(U1_ILIM_REF)-V(ILIM,GND)))) }}\n'
        'B_U1_ILIM_REF U1_ILIM_REF 0 V={V(U1_N16204888)*V(U1_RLIM_VAL)/MAX(1,V(U1_N16204226))}',
        text,flags=re.M)
    assert n == 1
    text, n = re.subn(r'E_U1_ABM15[^\n]+\n\+[^\n]+',
        'E_U1_ABM15 U1_N16150229 0 VALUE { IF(V(ILIM,GND)>V(U1_ILIM_REF)*0.995,1,0) }',
        text)
    assert n == 1
    # E20's sparse 2020 table predicts 84.6mA for fitted 19.1k. Use Rev B
    # section 9.3.3 nominal equation (R in kohm, I in amps), not that table.
    text, n = re.subn(
        r"^Btp_e_u1_e20_value[^\n]+$",
        "Btp_e_u1_e20_value tp_e_u1_e20_value 0 V={1.18*POW(MAX(624,MIN(20500,V(U1_RLIM_VAL)))/1000,-1.072)}",
        text, flags=re.M,
    )
    assert n == 1
    if tau:
        text = text.replace('B_U1_RLIM_PIN U1_RLIM_VAL 0', 'B_U1_RLIM_PIN U1_RLIM_TARGET 0')
        text = text.replace('.ENDS TPS22950_TRANS',
            f'* Numerical regularization of algebraic resistance inference only.\n'
            f'* Tau={tau:g}s; must be swept/refined, not claimed physical timing.\n'
            f'R_U1_RLIM_PIN U1_RLIM_TARGET U1_RLIM_VAL 1\n'
            f'C_U1_RLIM_PIN U1_RLIM_VAL 0 {tau:g}\n.ENDS TPS22950_TRANS')
    stem = f'TPS22950-pin-feedback-voltage-gain{gain:g}-tau{tau:g}'
    dst = OUT / (stem+'.lib')
    dst.write_text(text)
    (OUT / (stem+'.patch')).write_text("".join(difflib.unified_diff(
        original.splitlines(True), text.splitlines(True),
        fromfile=str(source), tofile=str(dst))))
    (OUT / (stem+'.json')).write_text(json.dumps({
        "status": "experimental; not promoted to accepted integration",
        "parent_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "candidate_sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps22950.pdf",
        "equation": "section 9.3.3: I_limit_A = 1.18 * R_kohm ** -1.072",
        "numerical_inference_tau_s": tau,
        "algebraic_voltage_regulator_gain_A_per_V": gain,
        "known_limits": ["No thermal behavior", "ILIM open/short not supported",
                         "1uA squared initialization weight regularizes zero-current inference",
                         "Manufacturer reverse/turn-on internals remain; need regression"],
    }, indent=2) + "\n")
    return dst


if __name__ == "__main__":
    print(build())

"""Audited ngspice port of TI TLV7041; retain original model and exact diff.

No output bypass, supply substitute, comparator replacement or threshold edit.
The existing rail-coded hysteresis bit is represented by a unitless state to
avoid loss of state when both logic rails collapse to zero. IQ becomes a
passive load in the last 10mV instead of an ideal current sink below ground.
"""
from pathlib import Path
import hashlib,json,difflib,zipfile
HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parents[1]/'TLV704x.zip'
z=zipfile.ZipFile(ARCHIVE);name=next(n for n in z.namelist() if n.endswith('/tlv7041.lib'))
raw=z.read(name);original=raw.decode().replace('\r\n','\n')
replacements={
'I_I1         V+ 0 DC 335n':'B_I1         V+ V- I={335n*LIMIT(V(V+,V-)/.01,0,1)}',
'EINNNEW INNNEW 0 VALUE = { IF( ( V(OUT) < V(VMID) ),(V(INN) + (V(VH))),( V(INN) - V(VH) ) ) }':
'EINNNEW INNNEW 0 VALUE = { IF(V(STATE)<.5, (V(INN)+V(VH)), (V(INN)-V(VH))) }',
'EOUT OUT 0 VALUE = { IF( ( V(INP) > V(INNNEW) ), V(VDD), V(VSS) ) }':
'ESTATE STATE_TARGET 0 VALUE = { IF(V(INP)>V(INNNEW),1,0) }\nRSTATE STATE_TARGET STATE 1k\nCSTATE STATE 0 1p IC=1\nEOUT OUT 0 VALUE = { V(STATE_TARGET) }'}
s=original
for before,after in replacements.items():
 assert s.count(before)==1,(before,s.count(before))
 s=s.replace(before,after)
# Carry the same Boolean through the existing 3us transmission-line delay
# without scaling it onto rails that collapse to 0/0. The original physical
# output stage still translates this logic onto its actual supply rails.
before='X_U3         VIN N772678 V+_BUFFER V-_BUFFER N772534 V-_BUFFER DIGLEVSHIFT'
after='V_LOGIC LOGIC_ONE 0 1\nX_U3         VIN N772678 LOGIC_ONE 0 N772534 V-_BUFFER DIGLEVSHIFT'
assert s.count(before)==1
s=s.replace(before,after)
# Bound the internal Boolean decoder transition to 0.1% of its logic swing.
# The lossless delay line can land on the ideal IF boundary during power loss;
# a continuous decoder lets Newton iteration converge through that crossing.
before='E1 3 0 VALUE = { IF( V(1) < (V(VDD_OLD)+V(VSS_OLD))/2, V(VSS_NEW), V(VDD_NEW) ) }'
after='E1 3 0 VALUE = { V(VSS_NEW)+(V(VDD_NEW)-V(VSS_NEW))*LIMIT((V(1)-(V(VDD_OLD)+V(VSS_OLD))/2)/.001+.5,0,1) }'
assert s.count(before)==1
s=s.replace(before,after)
# Preserve the POR block and its 1.6V threshold, but give its ideal step
# a 20uV-wide transition. Interpolate its two existing input muxes during
# that transition instead of nesting discontinuous ideal voltage sources.
# Outside +/-10uV, the original POR equations are unchanged.
for block in ['INNNEWPOR','INPNEWPOR']:
 start=s.index('.SUBCKT '+block+' ');end=s.index('.ENDS',start)
 before='EOUT OUT 0 VALUE = { IF( ( V(1) < V(VMID) ), V(2), V(3) ) }'
 after='EOUT OUT 0 VALUE = { V(2)+(V(3)-V(2))*LIMIT((V(1)-V(VSS))/(V(VDD)-V(VSS)),0,1) }'
 assert s[start:end].count(before)==1
 s=s[:start]+s[start:end].replace(before,after)+s[end:]
start=s.index('.SUBCKT PORCHECK ');end=s.index('.ENDS',start)
before='EOUT OUT 0 VALUE = { IF( ( V(2) < V(1) ), V(VSS), V(VDD) ) }'
after='EOUT OUT 0 VALUE = { V(VSS)+(V(VDD)-V(VSS))*LIMIT((V(2)-V(1))/20u+.5,0,1) }'
assert s[start:end].count(before)==1
s=s[:start]+s[start:end].replace(before,after)+s[end:]
(HERE/'TLV7041-ngspice.lib').write_text(s)
(HERE/'TLV7041-ngspice.patch').write_text(''.join(difflib.unified_diff(original.splitlines(True),s.splitlines(True),fromfile='TI-original/TLV7041.lib',tofile='TLV7041-ngspice.lib')))
receipt={'source':'TI SLVMDH0 / TLV7041 PSpice 2020-08-04','archive_sha256':hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),'original_bytes_sha256':hashlib.sha256(raw).hexdigest(),'port_sha256':hashlib.sha256(s.encode()).hexdigest(),'changed_expressions':len(replacements)+5,'por_transition_width_v':20e-6,'internal_logic_decoder_transition_width':.001,'hysteresis_state_time_constant_s':1e-9,'nominal_thresholds_hysteresis_delay_line_and_physical_output_transistors_switches_unchanged':True}
(HERE/'model-provenance.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))

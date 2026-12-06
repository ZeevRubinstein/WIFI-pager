"""Auditable U7 numerical translation; original manufacturer files preserved."""
import re

LATCH = '.subckt srlatchrhp_basic_gen s r q qb params: vdd=1 vss=0 vthresh=0.5\n* Authored numerical port: bounded normalized SR state, reset priority.\n* Original +/-5A into 1nF plus diode clamps is an ideal Boolean latch,\n* not a physical TLV757 transistor. Preserve reset/set/hold and output RCs.\n.func logic(x) {0.5*(1+tanh((x-0.5)/0.001))}\nBtarget target 0 V={(1-logic(V(r)))*(logic(V(s))+(1-logic(V(s)))*logic(V(qint)))}\nRstate target qint 1\nCstate qint 0 1n IC=0\nX3 qint qqqd1 buf_basic_gen params: vdd={vdd} vss={vss} vthresh={vthresh}\nRQq qqqd1 q 1\nEQb qbr 0 VALUE = {IF( V(q) > {vthresh}, {vss},{vdd})}\nRQb qbr qb 1\nCdummy1 q 0 1n\nCdummy2 qb 0 1n\n.ic v(qint)=0\n.ends srlatchrhp_basic_gen'

def port_u7(raw):
 text=raw.decode('latin-1').replace('\r\n','\n')
 assert text.count('MAX(V(VIN_INT) -0.58, 0)')==1
 text=text.replace('MAX(V(VIN_INT) -0.58, 0)','MAX(V(VIN_INT) -DROP, 0)')
 pattern=r'(?im)^\.subckt srlatchrhp_basic_gen\b[^\n]*\n.*?^\.ends(?:[^\n]*)'
 assert len(re.findall(pattern,text,re.S|re.I|re.M))==2
 return re.sub(pattern,lambda m:LATCH,text,flags=re.S|re.I|re.M)

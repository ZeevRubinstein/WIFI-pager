"""Event-aware numerical approximation preserving original static logic.

Original RC/device networks are untouched. ADC and DAC introduce declared
finite timing; this is not exact transient equivalence or a silicon model.
"""
import re


def event_source(text, name, margin, invert, high, low='0'):
    pattern = r'(?m)^'+re.escape(name)+r'\s+([^\n]+)(?:\n\+[^\n]*)*'
    matches = list(re.finditer(pattern,text))
    assert len(matches)==1,(name,len(matches))
    m = matches[0]
    tokens = m.group(0).split()
    assert tokens[3].upper()=='VALUE'
    stem = 'evt_'+name.lower()
    state = f'(1-V({stem}_level))' if invert else f'V({stem}_level)'
    expression = f'({low})+(({high})-({low}))*{state}'
    new = '\n'.join([
        f'B{stem}_input {stem}_input 0 V={{ {margin} }}',
        f'A{stem}_adc [{stem}_input] [{stem}_digital] u10_evt_adc',
        f'A{stem}_dac [{stem}_digital] [{stem}_level] u10_evt_dac',
        f'{name} {tokens[1]} {tokens[2]} VALUE {{ {expression} }}'])
    return text[:m.start()]+new+text[m.end():]


def port(original, edge, model_kind):
    # Every margin uses the ADC's >=0 definition, with inversion when strict
    # comparison is required. The original true/false values remain below.
    decisions = {
        'E_U3_ABM1':('V(ON_INT)-0.5',False,'V(VIN)'),
        'E_U3_ABM2':('V(ON_INT)-0.5',True,'V(VIN)'),
        'E_U1_ABM4':('V(ON_INT)-0.5',True,'V(U1_VIN_INT)'),
        'E_U1_ABM16':('V(ON_INT)-0.5',True,'V(U1_VIN_INT)'),
        'E_U1_ABM3':('V(U1_N16088617)-0.5',False,'V(U1_VIN_INT)'),
        'G_U1_ABMII4':('0.5-V(VRCP)',True,'0.66m'),
        'E_U1_ABM15':(('V(U1_N16204888)*0.995-V(U1_I_SENSE)' if model_kind=='parent' else '0.5*0.995-V(ILIM,GND)'),True,'1'),
        'E_U2_ABM6':('0.5-V(U2_ON_INT1)',True,'V(VIN)'),
        'E_U2_ABM5':('V(U2_ON_INT1)-0.5',True,'V(VIN)'),
    }
    text = original
    edits = []
    for name,(margin,invert,high) in decisions.items():
        text = event_source(text,name,margin,invert,high)
        edits.append(name)
    gates = {
        'AND2_BASIC_GEN':('-MIN(V(A)-VTHRESH,V(B)-VTHRESH)',True),
        'INV_BASIC_GEN':('VTHRESH-V(A)',False),
        'BUF_BASIC_GEN':('VTHRESH-V(A)',True),
        'NOR2_BASIC_GEN':('-MAX(V(A)-VTHRESH,V(B)-VTHRESH)',False),
    }
    for name,(margin,invert) in gates.items():
        match = re.search(r'(?is)(\.SUBCKT '+name+r'[^\n]*\n)(.*?)(\.ENDS '+name+r')',text)
        assert match
        body = event_source(match.group(2),'E_ABMGATE',margin,invert,'VDD','VSS')
        assert 'RINT YINT Y 1\nCINT Y 0 1n\n' in body
        text = text[:match.start(2)]+body+text[match.end(2):]
        edits.append(name+'/E_ABMGATE')
    text = event_source(text,'EHYS','VTHRESH-V(1)',True,'-V(HYS)')
    text = event_source(text,'EOUT','V(INM1)-V(INP2)',True,'VDD','VSS')
    edits += ['COMPHYS_BASIC_GEN/EHYS','COMPHYS_BASIC_GEN/EOUT']
    assert len(edits)==15
    extra = ('* Numerical event approximation; original analog networks retained.\n'
             f'.model u10_evt_adc adc_bridge(in_low=0 in_high=0 rise_delay={edge:.12g} fall_delay={edge:.12g})\n'
             f'.model u10_evt_dac dac_bridge(out_low=0 out_high=1 out_undef=0.5 input_load=0 t_rise={edge:.12g} t_fall={edge:.12g})\n')
    text = text.replace('.SUBCKT TPS22950_TRANS',extra+'.SUBCKT TPS22950_TRANS',1)
    return text,edits

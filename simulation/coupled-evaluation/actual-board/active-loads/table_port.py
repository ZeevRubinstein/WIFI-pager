"""Translate TI TABLE sources without ngspice's implicit 10% corner rounding.

All original coordinates, control expressions, polarities and device names
remain. Explicit clamped linear segments avoid both implicit rounding and
catastrophic cancellation found at knots with XSPICE's 1e-12 radius. No new
physical component, supply bypass or fault override is introduced.
"""
import re,json,pathlib,hashlib,difflib
HERE=pathlib.Path(__file__).resolve().parent
def statements(text):
    groups=[]
    for line in text.splitlines(True):
        if line.lstrip().startswith('+') and groups:groups[-1].append(line)
        else:groups.append([line])
    return groups
def port_tables(raw,smoothing=0):
    text=raw.decode('latin-1').replace('\r\n','\n');out=[];tables=[]
    for group in statements(text):
        line=' '.join(l.strip().lstrip('+').strip() for l in group)
        match=re.fullmatch(r'([EG]\S+)\s+(\S+)\s+(\S+)\s+TABLE\s*\{([^}]+)\}\s*(.*)',line,re.I)
        if not match:out.extend(group);continue
        name,p,n,expr,values=match.groups()
        tokens=[v for v in re.split(r'[(),\s=]+',values) if v]
        assert len(tokens)>=4 and len(tokens)%2==0,(name,tokens)
        pairs=list(zip(tokens[::2],tokens[1::2]));prefix='tp_'+name.lower()
        x=f'V({prefix}_input)'
        function=tokens[-1]
        for (x1,y1),(x2,y2) in reversed(list(zip(pairs,pairs[1:]))):
            linear=f'({y1})+(({x})-({x1}))*(({y2})-({y1}))/(({x2})-({x1}))'
            function=f'IF(({x})<=({x2}),({linear}),({function}))'
        function=f'IF(({x})<=({tokens[0]}),({tokens[1]}),({function}))'
        out.append(f'* TABLE port: original coordinates; '+(f'controlled XSPICE smoothing fraction {smoothing:g}.\n' if smoothing else 'explicit clamped linear interpolation.\n'))
        out.append(f'{name} {p} {n} {prefix}_value 0 1\n')
        out.append(f'B{prefix}_input {prefix}_input 0 V={{ {expr} }}\n')
        if smoothing:
            out.append(f'A{prefix} %v({prefix}_input) %v({prefix}_value) {prefix}_model\n')
            out.append(f'.model {prefix}_model pwl(x_array=[{" ".join(tokens[::2])}] y_array=[{" ".join(tokens[1::2])}] input_domain={smoothing:g} fraction=true limit=true)\n')
        else:out.append(f'B{prefix}_value {prefix}_value 0 V={{ {function} }}\n')
        tables.append(dict(name=name,positive=p,negative=n,expression=expr,pairs=pairs,original=line))
    return ''.join(out),tables
def write(part,smoothing=0):
    src={'U3':HERE/'models/TPS63000_TRANS.lib','U10':HERE.parent/'models/TPS22950.lib'}[part]
    raw=src.read_bytes();translated,tables=port_tables(raw,smoothing)
    syntax=translated.count('PARAMS: PARAMS:');translated=translated.replace('PARAMS: PARAMS:','PARAMS:')
    out=HERE/'reference-review';out.mkdir(exist_ok=True)
    stem=part+'-table-port'+(f'-smooth{smoothing:g}' if smoothing else '')
    dst=out/(stem+'.lib');dst.write_text(translated)
    (out/(stem+'.patch')).write_text(''.join(difflib.unified_diff(raw.decode('latin-1').replace('\r\n','\n').splitlines(True),translated.splitlines(True),fromfile=str(src),tofile=str(dst))))
    (out/(stem+'.json')).write_text(json.dumps(dict(original_sha256=hashlib.sha256(raw).hexdigest(),port_sha256=hashlib.sha256(translated.encode()).hexdigest(),tables=tables,duplicate_params_fixed=syntax,smoothing_fraction=smoothing,qualification='pending',source='https://sourceforge.net/p/ngspice/support-requests/69/'),indent=2))
    return dst
if __name__=='__main__':
    for p in ['U3','U10']:print(write(p))

"""Synthetic credentials in NVS only; preserve every application/bootloader byte."""
import pathlib,subprocess,sys,json,secrets,time,hashlib,os
HERE=pathlib.Path(__file__).resolve().parent;PROJECT=HERE.parents[3];P=HERE/'private'
P.mkdir(exist_ok=True,mode=0o700);P.chmod(0o700)
def run(*cmd):subprocess.run(list(map(str,cmd)),check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if not (P/'secrets.json').exists():
 (P/'secrets.json').write_text(json.dumps({'caller':secrets.token_urlsafe(32),'devices':[{'id':'pager-active','token':secrets.token_urlsafe(32)}],'psk':secrets.token_urlsafe(18)}))
 (P/'openssl.cnf').write_text('''[req]
distinguished_name=dn
x509_extensions=cert
prompt=no
[dn]
CN=Pager local simulation CA
[cert]
basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign
[server]
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:10.0.2.2,IP:127.0.0.1
''')
 run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',P/'ca.key','-out',P/'ca.pem','-days','365','-config',P/'openssl.cnf')
 run('openssl','req','-new','-newkey','rsa:2048','-nodes','-keyout',P/'server.key','-out',P/'server.csr','-subj','/CN=10.0.2.2')
 run('openssl','x509','-req','-in',P/'server.csr','-CA',P/'ca.pem','-CAkey',P/'ca.key','-CAcreateserial','-out',P/'server.pem','-days','300','-extfile',P/'openssl.cnf','-extensions','server')
# Arduino's bundled mbedTLS verifies DNS names; use a private test hostname
# resolved by the simulator, without changing host DNS or disabling TLS checks.
cert_cfg=(P/'openssl.cnf').read_text().replace('subjectAltName=IP:10.0.2.2,IP:127.0.0.1','subjectAltName=DNS:pager-active.test,IP:10.0.2.2,IP:127.0.0.1')
(P/'openssl.cnf').write_text(cert_cfg)
run('openssl','x509','-req','-in',P/'server.csr','-CA',P/'ca.pem','-CAkey',P/'ca.key','-CAcreateserial','-out',P/'server.pem','-days','300','-extfile',P/'openssl.cnf','-extensions','server')
s=json.loads((P/'secrets.json').read_text())
cfg={'url':'https://pager-active.test:18443','token':s['devices'][0]['token'],'ca':(P/'ca.pem').read_text(),'networks':[{'ssid':'pager-local-validation','password':s['psk']}]}
(P/'config.json').write_text(json.dumps(cfg)+'\0')
(P/'nvs.csv').write_text('key,type,encoding,value\npager,namespace,,\ncfg_e,file,binary,'+str(P/'config.json')+'\n')
run(sys.executable,PROJECT/'simulation/esp32/tools/nvs_partition_gen.py','generate',P/'nvs.csv',P/'nvs.bin','0x10000')
original=(HERE.parent/'build/pager.bin').read_bytes();data=bytearray(original);data[0x7e0000:0x7f0000]=(P/'nvs.bin').read_bytes()
assert data[:0x7e0000]==original[:0x7e0000] and data[0x7f0000:]==original[0x7f0000:]
(P/'pager.bin').write_bytes(data)
(P/'ap.txt').write_text('ssid=pager-local-validation,chan=6,psk='+s['psk']+',epoch='+str(int(time.time())))
for f in P.iterdir():
 if f.is_file():f.chmod(0o600)
sha=lambda b:hashlib.sha256(b).hexdigest()
(HERE/'provisioning-manifest.json').write_text(json.dumps({'changed_range':'NVS configuration partition only: 0x7e0000..0x7effff','production_flash_sha256':sha(original),'configured_flash_sha256':sha(data),'application_and_boot_bytes_unchanged':True,'network':'Synthetic WPA2-PSK AP; local HTTPS service; certificate verification remains enabled'},indent=2))
print('Prepared private local WPA2/TLS configuration; production application bytes unchanged')

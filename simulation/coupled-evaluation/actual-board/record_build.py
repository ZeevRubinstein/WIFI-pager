"""Record the exact production sources and built artifacts used in this run."""
import pathlib,json,hashlib,shutil
HERE=pathlib.Path(__file__).resolve().parent;PROJECT=HERE.parents[2]
files=list((PROJECT/'firmware/src').glob('*'))+[PROJECT/'firmware/platformio.ini',PROJECT/'firmware/partitions.csv']
manifest={str(f.relative_to(PROJECT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(files) if f.is_file()}
(HERE/'build/source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
for name in ['firmware.bin','firmware.elf','bootloader.bin','partitions.bin']:
    shutil.copyfile(PROJECT/'firmware/.pio/build/pager'/name,HERE/'build'/name)

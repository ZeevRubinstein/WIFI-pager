import fs from 'node:fs/promises';
import path from 'node:path';
import { FileBlob, SpreadsheetFile } from '@oai/artifact-tool';
const out=path.resolve(import.meta.dirname,'quotes/2026-12-04-direct');
for(const vendor of ['jlc','pcbway']){
  const dest=path.join(out,vendor);
  const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(path.join(dest,`Pager-Compact-${vendor.toUpperCase()}-BOM-QUOTE-ONLY.xlsx`)));
  const ranges=vendor==='jlc'?[['module','A36:G43']]:[['module','A41:I48'],['title','A1:I6']];
  for(const [name,range] of ranges){
    const png=await wb.render({sheetName:'BOM',range,scale:1,format:'png'});
    await fs.writeFile(path.join(dest,`bom-${name}-readback.png`),new Uint8Array(await png.arrayBuffer()));
  }
}
console.log('Saved XLSX module and title previews rendered.');

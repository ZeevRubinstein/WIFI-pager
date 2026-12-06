// Supplier upload tables from the checked native-board quotation datasets.
// Runtime: bundled Node + @oai/artifact-tool, never project dependency installs.
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const root=path.resolve(import.meta.dirname,'../..');
const out=path.join(root,'design-studies/compact-radio/quotes/2026-12-04-direct');
const data=JSON.parse(await fs.readFile(path.join(out,'quote-data.json'),'utf8'));
const parts=data.parts;
if(parts.length!==49||parts.reduce((n,p)=>n+p.quantity_per_pager,0)!==105)throw Error('Wrong BOM scope');
const reports=[];
const csv=rows=>rows.map(r=>r.map(v=>`"${String(v??'').replaceAll('"','""')}"`).join(',')).join('\r\n')+'\r\n';
const digest=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');

function style(sheet,rows,cols,headerRow,widths){
  const end=String.fromCharCode(64+cols);
  const range=sheet.getRange(`A${headerRow}:${end}${headerRow+rows}`);
  range.format.font={name:'Arial',size:10,color:'#172C3B'};
  range.format.verticalAlignment='center';
  range.format.rowHeight=37;
  range.format.wrapText=true;
  const head=sheet.getRange(`A${headerRow}:${end}${headerRow}`);
  head.format.fill='#263E52';
  head.format.font={name:'Arial',size:10,bold:true,color:'#FFFFFF'};
  head.format.horizontalAlignment='center';
  for(let i=0;i<cols;i++)sheet.getRangeByIndexes(headerRow-1,i,rows+1,1).format.columnWidth=widths[i];
  sheet.showGridLines=false;
  sheet.freezePanes.freezeRows(headerRow);
}

for(const vendor of ['jlc','pcbway']){
  const dest=path.join(out,vendor);
  const book=Workbook.create();const sheet=book.worksheets.add('BOM');
  let rows,header,first,widths;
  if(vendor==='jlc'){
    first=1;header=['Comment','Designator','Footprint','JLCPCB Part #','Manufacturer Part Number','Quantity','Manufacturer'];
    rows=parts.map(p=>[p.values.join(' / '),p.designators.join(','),p.footprint.split(':')[1],p.quote_jlc_code,p.mpn,p.quantity_per_pager,p.manufacturer]);
    widths=[26,40,46,17,34,10,27];
  }else{
    first=6;header=['Item #','*Designator','*Qty','Manufacturer','*Mfg Part #','Description / Value','*Package/Footprint ','Type','Your Instructions / Notes'];
    rows=parts.map((p,i)=>[i+1,p.designators.join(','),p.quantity_per_pager,p.manufacturer,p.mpn,p.values.join(' / '),p.footprint.split(':')[1],'SMD',p.assembly_notes.join(' ')]);
    widths=[9,40,9,27,34,26,46,10,66];
    sheet.getRange('B2').values=[['Wi-Fi pager Compact Direct — QUOTATION ONLY']];
    sheet.getRange('B2').format.font={name:'Arial',size:14,bold:true};
    sheet.getRange('B3').values=[['Quantity column is per PCB. Quote FIVE fabricated and FIVE assembled boards.']];
    sheet.getRange('B4').values=[['Not released for manufacture. Exact MPNs; identify shortages instead of omitting parts.']];
    sheet.getRange('B3:B4').format.font={name:'Arial',size:10};
  }
  sheet.getRangeByIndexes(first-1,0,rows.length+1,header.length).values=[header,...rows];
  style(sheet,rows.length,header.length,first,widths);
  // A larger reference list and the BGA notes need more room than single-ref rows.
  for(let i=0;i<parts.length;i++){
    const n=Math.max(parts[i].designators.join(',').length/34, vendor==='pcbway'?parts[i].assembly_notes.join(' ').length/62:1);
    sheet.getRangeByIndexes(first+i,0,1,header.length).format.rowHeight=Math.max(37,Math.ceil(n)*14+10);
  }
  const qcol=vendor==='jlc'?'F':'C';
  sheet.getRange(`${qcol}${first+1}:${qcol}${first+rows.length}`).format.numberFormat='0';
  sheet.getRange(`${qcol}${first+1}:${qcol}${first+rows.length}`).format.horizontalAlignment='right';
  book.recalculate();
  const actual=sheet.getRangeByIndexes(first,0,rows.length,header.length).values;
  if(JSON.stringify(actual)!==JSON.stringify(rows))throw Error(`${vendor}: table write mismatch`);
  const errors=await book.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!',options:{useRegex:true,maxResults:10},maxChars:1000});
  for(const [label,start,count] of [['head',first,9],['middle',first+20,7],['tail',first+42,7]]){
    const preview=await book.render({sheetName:'BOM',range:`A${start}:${String.fromCharCode(64+header.length)}${start+count}`,scale:1,format:'png'});
    await fs.writeFile(path.join(dest,`bom-${label}-preview.png`),new Uint8Array(await preview.arrayBuffer()));
  }
  const filename=`Pager-Compact-${vendor.toUpperCase()}-BOM-QUOTE-ONLY.xlsx`;
  await(await SpreadsheetFile.exportXlsx(book)).save(path.join(dest,filename));
  // Supplier CSVs are serialized from the authored Artifact Tool cell values.
  if(vendor==='jlc')await fs.writeFile(path.join(dest,'Pager-Compact-JLC-BOM-QUOTE-ONLY.csv'),csv([header,...actual]));
  const posBook=Workbook.create(),pos=posBook.worksheets.add('CPL');
  const posRows=data.variants[vendor].positions;
  const posHeader=['Designator','Mid X','Mid Y','Rotation','Layer'];
  pos.getRange('A1:E106').values=[posHeader,...posRows];
  style(pos,105,5,1,[16,17,17,17,12]);
  pos.getRange('B2:D106').format.numberFormat='0.000000';
  posBook.recalculate();
  const actualPos=pos.getRange('A2:E106').values;
  if(JSON.stringify(actualPos)!==JSON.stringify(posRows))throw Error(`${vendor}: CPL mismatch`);
  await fs.writeFile(path.join(dest,`Pager-Compact-${vendor.toUpperCase()}-CPL-QUOTE-ONLY.csv`),csv([posHeader,...actualPos]));
  const preview=await posBook.render({sheetName:'CPL',range:'A1:E10',scale:1,format:'png'});
  await fs.writeFile(path.join(dest,'cpl-preview.png'),new Uint8Array(await preview.arrayBuffer()));
  reports.push({vendor,spreadsheet:filename,line_items:49,placements:105,unmapped_JLC_MPNs:vendor==='jlc'?data.unmapped_JLC_MPNs:[],error_scan:errors.ndjson});
}
await fs.writeFile(path.join(out,'spreadsheet-check.json'),JSON.stringify({status:'supplier_tables_authored_and_compared_to_quote_data',release_ready:false,reports,source_sha256:digest(await fs.readFile(path.join(out,'quote-data.json'))),builder_sha256:digest(await fs.readFile(import.meta.filename))},null,2)+'\n');
console.log(JSON.stringify(reports.map(({error_scan,...r})=>r),null,2));

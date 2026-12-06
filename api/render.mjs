import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
export function render(page) {
  return new Promise((resolve,reject)=>{
    const child=spawn(fileURLToPath(new URL('pager-render',import.meta.url)),[],{stdio:['pipe','pipe','inherit']});
    let output='';
    child.stdout.on('data',chunk=>{output+=chunk});
    child.on('error',reject);child.stdin.on('error',reject);
    child.on('close',code=>{try{if(code!==0)throw Error('Rasterizer failed');resolve(JSON.parse(output))}catch(e){reject(e)}});
    child.stdin.end(JSON.stringify(page));
  });
}

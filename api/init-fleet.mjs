// Create local credentials once. Keep this directory out of supplier packages.
import {randomBytes} from 'node:crypto';
import {mkdirSync, writeFileSync} from 'node:fs';
import {resolve, join} from 'node:path';

if (process.argv.length !== 3) {
  console.error('Usage: node api/init-fleet.mjs NEW_PRIVATE_DIRECTORY');
  process.exit(2);
}
const directory = resolve(process.argv[2]);
// Exclusive directory creation prevents accidental credential replacement.
mkdirSync(directory, {mode:0o700});
const token = () => randomBytes(32).toString('hex');
writeFileSync(join(directory,'caller-token.txt'), token()+'\n', {mode:0o600, flag:'wx'});
writeFileSync(join(directory,'devices.json'), JSON.stringify(
  Array.from({length:5}, (_,i) => ({id:`pager-${i+1}`, token:token()})), null, 2)+'\n', {mode:0o600, flag:'wx'});
console.log('Created five pager identities in '+directory);
console.log('Secrets are saved in caller-token.txt and devices.json; no secrets were printed.');

import { readFile } from 'node:fs/promises';
import { QueryEngine } from '@comunica/query-sparql';


const source = { type: 'sparql', value: `http://127.0.0.1:${process.env.PORT}/` };
const client = new QueryEngine();
const query = await readFile('query.rq', 'utf8');
const bindings = await client.queryBindings(query, { sources: [source] });
const rows = await bindings.toArray();
const result = rows.map(row => Object.fromEntries(
  [...row].map(([variable, term]) => [variable.value, term.value]),
));

console.log(JSON.stringify(result, null, 2));

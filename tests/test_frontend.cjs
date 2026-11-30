const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const script = fs.readFileSync('static/js/app.js', 'utf8');
const start = script.indexOf('function escHtml(');
const end = script.indexOf('\nfunction scrollToBottom', start);
const context = vm.createContext({});
vm.runInContext(script.slice(start, end), context);
const output = context.formatAnswer('<img src=x onerror="alert(1)"> **bold**');
assert(!output.includes('<img'));
assert(output.includes('&lt;img'));
assert(output.includes('<strong>bold</strong>'));
const cardsStart = script.indexOf('function buildSourcesHtml(');
const cardsEnd = script.indexOf('\nfunction appendBotMsg', cardsStart);
vm.runInContext('let sourceCounter = 0; const settings = {sources: {}};\n' + script.slice(cardsStart, cardsEnd), context);
const sources = [
  {source: 'Gita', reference: 'Bhagavad Gita 2.47', citation_id: 'S1', text: 'Act wisely.', cited: true},
  {source: 'Other', reference: 'Unrelated passage', citation_id: 'S2', cited: false},
];
const cards = context.buildSourcesHtml(sources, 'ok');
assert(cards.includes('Sources (1)'));
assert(cards.includes('Bhagavad Gita 2.47'));
assert(!/Unrelated passage|\bS[12]\b|similarity/i.test(cards));
assert(context.buildSourcesHtml(sources, 'generation_unavailable').includes('Retrieved passages (2)'));
assert.equal(context.buildSourcesHtml([], 'no_results'), '');
assert(!script.includes("fetch('/api/initialize'"));
console.log('Frontend rendering regression checks passed');

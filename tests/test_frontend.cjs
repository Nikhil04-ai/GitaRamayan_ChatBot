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
assert(!script.includes("fetch('/api/initialize'"));
console.log('Frontend rendering regression checks passed');

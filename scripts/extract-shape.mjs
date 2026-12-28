const fs = require('fs');
const vm = require('vm');
let code = fs.readFileSync('c:/Users/hp/Desktop/excelerate/src/data.js', 'utf8');
const names = ['SUBJECTS','QUESTIONS','FIGURES','QUESTION_HISTORY','QUESTION_DISCUSSION','WALKTHROUGHS','ATTEMPTS','REVIEW_ITEMS','COMMUNITY_POSTS','TEACHER_NOTES','NOTIFICATIONS','CLASSES','PROFILES','CLASS_STUDENTS','CLASS_SHARED','CLASS_ATTEMPTS','STUDENT_DETAIL','CODE_WORKSPACES','ASSISTANT_PROMPTS'];
for (const n of names) {
  code = code.replace(new RegExp('(const|let|var)\\s+' + n + '\\s*=', 'g'), 'globalThis.' + n + ' =');
}
const sandbox = {
  console, Math, Date, JSON, Array, Object, String, Number, Boolean, RegExp, Map, Set, undefined,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox, { timeout: 15000, filename: 'data.js' });
const out = {};
for (const k of names) {
  const v = sandbox[k];
  if (v === undefined) { out[k] = 'MISSING'; continue; }
  if (Array.isArray(v)) {
    out[k] = { type: 'array', len: v.length, sample0: v[0], sample1: v[1] || null };
  } else if (typeof v === 'object' && v !== null) {
    const keys = Object.keys(v);
    out[k] = { type: 'object', keyCount: keys.length, keys: keys.slice(0, 15), sampleKey: keys[0], sample: v[keys[0]] };
  }
}
fs.writeFileSync('c:/Users/hp/Desktop/excelerate-backend/scripts/_shape.json', JSON.stringify(out, null, 2));
console.log('wrote shape json');
for (const k of names) {
  const s = out[k];
  if (typeof s === 'string') console.log(k, s);
  else if (s.type === 'array') console.log(k, 'array', s.len);
  else console.log(k, 'object', s.keyCount, 'keys');
}

import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const css=fs.readFileSync(new URL('../src/style.css',import.meta.url),'utf8');
const tokens=(dark)=>{const out={};for(const m of css.matchAll(/(:root|html\[data-theme=dark\])\s*\{([^}]+)\}/g)){if(m[1]!==':root'&&!dark)continue;for(const v of m[2].matchAll(/--([\w-]+):\s*(#[\da-f]{3,6})(?:;|$)/gi))out[v[1]]=v[2];}return out;};
function luminance(hex){let h=hex.slice(1);if(h.length===3)h=[...h].map(c=>c+c).join('');return [0,2,4].map((i)=>parseInt(h.slice(i,i+2),16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0)}
function contrast(a,b){const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)}
for(const dark of [false,true])test(`${dark?'dark':'light'} theme text contrast`,()=>{const t=tokens(dark);if(dark){/* dark declarations override root defaults irrespective of their source ordering */const base=tokens(false);Object.assign(base,t);for(const m of css.matchAll(/html\[data-theme=dark\]\s*\{([^}]+)\}/g))for(const v of m[1].matchAll(/--([\w-]+):\s*(#[\da-f]{3,6})(?:;|$)/gi))base[v[1]]=v[2];Object.assign(t,base)}for(const [a,b] of [['text','surface'],['text','bg'],['muted','surface'],['muted','bg'],['accent','surface'],['accent','accent-soft'],['on-accent','primary'],['side-text','sidebar'],['nav-active-text','nav-active'],['success-text','surface'],['success-text','accent-soft']]){const r=contrast(t[a],t[b]);assert.ok(r>=4.5,`${a}/${b}: ${r.toFixed(2)}`)}});

// Smoke test: run the generated page's JS against the fresh data in a DOM stub.
//  1. render every tab x filter variant (fails on throw, empty output, "undefined"/NaN)
//  2. CLICK every wired control (tabs, chips, segmented switches, buttons, search) so a broken
//     onclick handler fails CI too
// Usage: node tests/smoke.js site/index.html
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync(process.argv[2] || 'site/index.html', 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
if (!scripts.length) throw new Error('no inline script');

const els = {};
const lastLists = [];
const unesc = s => s.replace(/&#39;/g, "'").replace(/&amp;/g, '&').replace(/&quot;/g, '"');
function qsa(sel) {
  let src, re, key;
  if (sel === '#tabs button') { src = el('tabs').innerHTML; re = /data-tab="([^"]*)"/g; key = 'tab'; }
  else if (sel.includes('[data-v]')) { src = el('main').innerHTML; re = /<button[^>]*data-v="([^"]*)"/g; key = 'v'; }
  else if (sel.includes('[data-have]')) { src = el('main').innerHTML; re = /data-have="([^"]*)"/g; key = 'have'; }
  else if (sel === '.chip') { src = el('main').innerHTML; re = /class="chip[^"]*" data-v="([^"]*)"/g; key = 'v'; }
  else return [];
  const out = [...src.matchAll(re)].map(m => ({ dataset: { [key]: unesc(m[1]) }, onclick: null }));
  lastLists.push(out);
  return out;
}
function el(id) {
  return els[id] || (els[id] = { id, innerHTML: '', textContent: '', value: '', href: '', style: {}, dataset: {},
    setAttribute() {}, getAttribute() { return null; }, focus() {}, setSelectionRange() {}, querySelectorAll: qsa });
}
const ctx = { document: { getElementById: el, querySelectorAll: qsa, documentElement: { setAttribute() {}, getAttribute() { return null; } } },
  console, Date, Math, JSON, Set, Map, Object, Array, String, Number, RegExp, Error,
  localStorage: { getItem: () => null, setItem() {} }, matchMedia: () => ({ matches: false }), window: { scrollTo() {}, addEventListener() {} },
  location: { hash: '' }, history: { pushState() {}, replaceState() {} }, URLSearchParams,
  __lastLists: lastLists, __el: el };
vm.createContext(ctx);
const harness = `
;globalThis.__run = () => {
  const out = {};
  const check = (label) => {
    const h = document.getElementById('main').innerHTML;
    if (!h || h.length < 50) throw new Error('empty render ' + label);
    const bad = h.search(/undefined|NaN/);
    if (bad >= 0) throw new Error('undefined/NaN in ' + label + ': ' + h.slice(Math.max(0, bad - 120), bad + 40));
    return h;
  };
  const reset = (tab) => Object.assign(state, {tab, q:'', cardType:'personal', limit:50, cats:new Set(), newOnly:false, noFee:false, reachable:false,
                                               bankSec:'all', st:'', noDD:false, bankSort:'doc', sort:'rank', issuer:'', mine:false, cbMin:'0', cbElev:false, cbSort:'rate'});
  const firstProg = (DATA.transfers || [])[0];
  const variants = [{}, {cardType:'business'}, {noFee:true}, {reachable:true}, {q:'chase'}, {newOnly:true},
                    {cats:new Set(['Shopping & Card-Linked Offers'])}, {cats:new Set([firstProg ? firstProg.from : 'x'])},
                    {mine:true}, {cbMin:'10'}, {cbElev:true, cbSort:'name'}, {issuer:'Chase'}, {issuer:'Discover', cardType:'business'}, {sort:'value'}, {sort:'back'}, {sort:'spend'}, {sort:'fee', cardType:'business'}, {sort:'ends'}, {bankSec:'state'}, {cats:new Set(['Worse'])}, {bankSec:'business', noDD:true}, {st:'MI'}, {st:'CA', bankSort:'amount'}, {limit:1000}];
  for (const t of TABS) for (const v of variants) { reset(t.id); Object.assign(state, v); render(); out[t.id] = check(t.id + ' ' + JSON.stringify(v)).length; }

  // scraped text must not become markup, and a javascript: link must not be clickable
  const evil = {...DATA.news[0], title:'<img src=x onerror=alert(1)>zqz', link:'javascript:alert(1)', source:'<b>s</b>', sources:['s']};
  DATA.news.unshift(evil); reset('news'); state.q = 'zqz'; render();
  const eh = document.getElementById('main').innerHTML.split('class="grid"')[1] || '';
  if (!eh.includes('zqz') || /<img|javascript:|<b>s/.test(eh)) throw new Error('unsafe feed content rendered: ' + eh.slice(0, 200));
  DATA.news.shift();

  // each sort really orders the list
  const cards = DATA.offers.filter(o => !o.business), by = k => [...cards].sort(SORTS[k][1]);
  if (by('value')[0].value !== Math.max(...cards.map(o => o.value || 0))) throw new Error('value sort');
  if (by('spend')[0].spend !== Math.min(...cards.filter(o => o.spend).map(o => o.spend_full || o.spend))) throw new Error('spend sort');
  if (by('fee')[0].annual_fee !== 0 || by('fee').at(-1).annual_fee === 0) throw new Error('fee sort');
  const ends = by('ends').map(o => o.expires).filter(Boolean);
  if (ends.join() !== [...ends].sort().join() || (ends.length && !by('ends')[0].expires)) throw new Error('end date sort');

  // a card marked as yours leaves the list, shows under My cards, and comes back
  const first = cards[0].name, listed = () => { render(); return __lastLists.at(-1).filter(b => b.dataset.have).map(b => b.dataset.have); };
  reset('offers'); if (!listed().includes(first)) throw new Error('first card not listed');
  toggleHave(first); if (listed().includes(first)) throw new Error('a card marked as yours is still listed');
  state.mine = true; if (listed().join() !== first) throw new Error('My cards should list exactly the marked card');
  toggleHave(first); reset('offers'); if (!listed().includes(first)) throw new Error('unmarking did not bring the card back');

  // a view survives the trip through the address bar, and a bad address changes nothing it shouldn't
  for (const v of [{tab:'offers'}, {tab:'offers', issuer:'U.S. Bank', sort:'back', noFee:true, cardType:'business', q:'a&b=c'}, {tab:'cashback', cbMin:'5', cbElev:true, cbSort:'name'}, {tab:'bank', st:'MI', noDD:true, bankSec:'state'},
                   {tab:'news', newOnly:true, cats:new Set(['Points, Awards & Transfers'])}]) {
    reset('offers'); Object.assign(state, v); const h = toHash();
    reset('how'); if (!fromHash(h) || toHash() !== h) throw new Error('address round trip: ' + h + ' -> ' + toHash());
    for (const k in v) if (k !== 'cats' && state[k] !== v[k]) throw new Error('address lost ' + k);
  }
  reset('offers'); if (toHash() !== '#offers') throw new Error('plain view should have a plain address: ' + toHash());
  if (fromHash('#nope') || fromHash('') || state.tab !== 'offers') throw new Error('unknown tab in the address');
  if (!fromHash('#offers?sort=zzz&type=zzz') || state.sort !== 'rank' || state.cardType !== 'personal') throw new Error('bad values in the address');

  // a portal that couldn't be read: its last rates show with their date, and never win "best"
  const keep = [DATA.portals, DATA.last_known];
  DATA.portals = [{store:'Zqz Shoes', query:'Zqz', befrugal:{rate:'3%', pct:3, url:'https://b/'}, best:'BeFrugal', best_pct:3}];
  DATA.last_known = {rakuten:{read:'2026-12-17T15:23:00+00:00', rates:[{query:'Zqz', store:'Zqz Shoes', rate:'12%', pct:12, url:'https://r/'},
                                                                       {query:'Qq', store:'Qq Only Rakuten', rate:'5%', pct:5, url:'https://r/q'}]}};
  reset('cashback'); render(); const ch = check('cashback with old rates');
  if (!/Rakuten couldn't be read/.test(ch) || !ch.includes('12%</a><br><small>on ') || !ch.includes('Qq Only Rakuten') || !ch.includes('<b>3%</b><br><small>BeFrugal')) throw new Error('old portal rates: ' + ch.slice(0, 900));
  [DATA.portals, DATA.last_known] = keep;

  if (staleNote(5) || staleNote(23.9) || !/ 1 day\./.test(staleNote(25)) || !/ 3 days\./.test(staleNote(80))) throw new Error('old-page notice');

  const stores = v => { reset('cashback'); Object.assign(state, v); render(); return (document.getElementById('main').innerHTML.match(/<tr><td>/g) || []).length; };
  const want = n => DATA.portals.filter(r => r.best_pct >= n).length;
  if (stores({}) !== want(-1) || stores({cbMin:'5'}) !== want(5) || stores({cbMin:'10'}) !== want(10)
      || stores({cbElev:true}) !== DATA.portals.filter(r => r.elevated).length) throw new Error('cash back filters');

  let clicks = 0;
  const click = (b, label) => { if (b && typeof b.onclick === 'function') { b.onclick(); clicks++; check('after click ' + label); } };
  renderTabs();
  const tabs = __lastLists[__lastLists.length - 1].slice();
  for (const tb of tabs) {
    click(tb, 'tab ' + tb.dataset.tab);
    const before = __lastLists.length; render();
    for (const l of __lastLists.slice(before).map(x => x.slice())) for (const b of l) { click(b, tb.dataset.tab + ' ' + JSON.stringify(b.dataset)); reset(tb.dataset.tab); render(); }
    for (const id of ['cbElev', 'cbSort', 'mineBtn', 'noFee', 'reach', 'newBtn', 'noDD', 'bankSort', 'more']) { const e = __el(id); click(e, tb.dataset.tab + ' #' + id); e.onclick = null; }
    const sel = __el('stSel'); if (typeof sel.onchange === 'function') { sel.onchange({target:{value:'NY'}}); clicks++; check(tb.dataset.tab + ' state select'); sel.onchange = null; }
    const so = __el('sortSel'); if (typeof so.onchange === 'function') { so.onchange({target:{value:'back'}}); clicks++; check(tb.dataset.tab + ' sort'); so.onchange = null; }
    const bk = __el('issuerSel'); if (typeof bk.onchange === 'function') { bk.onchange({target:{value:'Amex'}}); clicks++; check(tb.dataset.tab + ' issuer'); bk.onchange = null; }
    const q = __el('q'); if (typeof q.oninput === 'function') { q.oninput({target:{value:'amex', selectionStart:4}}); clicks++; check(tb.dataset.tab + ' search'); q.oninput = null; }
    reset(tb.dataset.tab);
  }
  out.clicks = clicks;
  return out;
};`;
vm.runInContext(scripts[scripts.length - 1] + harness, ctx, { filename: 'page.js' });
const res = ctx.__run();
if (!el('stats').innerHTML.includes('stat')) throw new Error('header stats did not render');
if (res.clicks < 15) throw new Error('too few controls exercised: ' + res.clicks);
console.log('smoke OK:', JSON.stringify(res));

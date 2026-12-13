// No dependencies or network: node --test scripts/test_workspace.cjs
// This exercises the production controller with a narrow DOM double; it is not a visual test.
const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync, existsSync } = require('node:fs');
const path = require('node:path');
const { recentOutputs, workSummary, mount } = require('../web/grok/zivora-workspace.js');
const web = path.join(__dirname, '..', 'web');

test('both real entry points load the work tray before the adapter and resolve local resources', () => {
  for (const page of ['index.html', 'grok/index.html']) {
    const html = readFileSync(path.join(web, page), 'utf8');
    const base = new URL(html.match(/<base href="([^"]+)"/)?.[1] || '.', 'https://example.invalid/' + page);
    const refs = Array.from(html.matchAll(/(?:href|src)="([^"]+)"/g), m => new URL(m[1], base).pathname);
    for (const asset of ['zivora-workspace.css', 'zivora-workspace.js', 'orca-adapter.js']) {
      assert.equal(refs.filter(p => p === '/grok/' + asset).length, 1);
      assert(existsSync(path.join(web, 'grok', asset)));
    }
    assert(refs.indexOf('/grok/zivora-workspace.js') < refs.indexOf('/grok/orca-adapter.js'));
  }
});

test('outputs exclude foreign files, prefer latest versions over pins and stop at three', () => {
  const f = (id, time, extra) => ({id, chat_id:'a', name:id + '.csv', created_at:time, ...extra});
  const files = [f('private', 99, {chat_id:'b'}), f('v1', 9, {series_id:'s', pinned:true, revision:1}),
    f('v3', 7, {series_id:'s', revision:3}), f('v2', 8, {series_id:'s', revision:2}),
    f('unscoped', 90, {chat_id:null}), f('empty', 100, {name:''}), f('bad/id', 77),
    f('new', 10), f('old', 2), f('forgotten', 1)];
  assert.deepEqual(recentOutputs(files, 'a').map(r => r.id), ['new', 'v3', 'old']);
  assert.deepEqual(recentOutputs(files, undefined), []);
});

test('summary only uses safe aggregate counts, never detached or private work', () => {
  const pending = { requests: new Map([['q', 'private']]), workers: new Map([['worker', 'private']]) };
  assert.equal(workSummary(pending, 'waiting'), '1 项等你处理 · 1 项后台工作');
  assert.equal(workSummary(pending, ''), '');
  assert.equal(workSummary(null, ''), '');
});

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.attrs = new Map();
    this.events = {};
    this.style = {setProperty() {}};
    this.textContent = '';
  }
  append(...children) {
    for (const child of children) {
      if (child.parentElement) {
        const old = child.parentElement;
        old.children = old.children.filter(n => n !== child);
      }
      child.parentElement = this;
      this.children.push(child);
    }
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  setAttribute(k,v) { this.attrs.set(k,v); }
  hasAttribute(k) { return this.attrs.has(k); }
  removeAttribute(k) { this.attrs.delete(k); }
  addEventListener(k,v) { this.events[k] = v; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  getBoundingClientRect() { return { bottom:50, right:1050 }; }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolled = true; }
  closest() { return null; }
  matches(key) {return this.className === key.slice(1);}
  contains(node) {return this === node || this.children.some(c => c.contains(node));}
  find(key) {
    if (key === this.id || key === this.className) return this;
    for (const child of this.children) { const hit = child.find(key); if (hit) return hit; }
  }
}
function environment(t) {
  const body = new Element('body'), main = new Element('main');
  const hdr = new Element('div'), identity = new Element('div'), row = new Element('div');
  hdr.className = 'sand-chat-header';
  body.append(main); main.append(hdr, row); hdr.append(identity);
  main.querySelector = key => key === '.sand-chat-header__identity-row' ? identity :
    key.includes('"q1@') ? row : null;
  const globals = {
    window:{addEventListener() {}}, innerWidth:1280, innerHeight:800,
    CSS:{escape:String}, location:{origin:'https://example.invalid'},
    document:{baseURI:'https://example.invalid/grok/', body, createElement:tag => new Element(tag),
      querySelector:selector => selector.startsWith('main.sand-chat') ? main : null},
  };
  const original = Object.fromEntries(Object.keys(globals).map(key => [key, global[key]]));
  Object.assign(global, globals);
  t.after(() => { for (const [k, v] of Object.entries(original)) {
    if (v === undefined) delete global[k]; else global[k] = v;
  }});
  const pending = [], downloads = [], routines = [];
  const work = mount({
    readOutputs:id => new Promise(resolve => pending.push({id, resolve})),
    saveOutput:async row => {downloads.push(row.id); return true;},
    openRoutines:id => routines.push(id),
  });
  const owner = {chatId:'a', requests:new Map([['q1',{data:'private'}]]), workers:new Map()};
  work.sync(owner, 'waiting'); work.sync(owner, 'waiting');
  const open = () => body.find('orca-tools').onclick();
  return {body, hdr, row, owner, work, open, pending, downloads, routines,
    dock:body.find('orca-dock'), trigger:body.find('orca-tools')};
}
const flush = () => new Promise(resolve => setImmediate(resolve));

test('opens in the real header; navigation to a live card never presses its action', async t => {
  const {hdr, row, owner, work, open, pending, dock, trigger} = environment(t);
  assert.equal(hdr.children.length, 2); // Existing identity + exactly one trigger.
  assert.equal(pending.length, 0); // No blanket file fetch during normal conversation.
  assert.equal(dock.find('orca-settings-entry').href, 'https://example.invalid/grok/settings.html');
  assert.equal(dock.find('orca-library-entry').href, 'https://example.invalid/grok/library.html');
  open();
  const jump = dock.find('zv-jump');
  assert.equal(jump.hidden, false);
  assert.equal(trigger.attrs.get('aria-expanded'), 'true');
  owner.requests.delete('q1');
  work.sync(owner, '');
  jump.onclick();
  assert(!row.focused);
  assert.equal(jump.hidden, true);
  owner.requests.set('q1', {});
  work.sync(owner, 'waiting');
  row.click = () => assert.fail('a row navigation is not approval');
  jump.onclick();
  assert(row.focused && row.scrolled && !dock.open);
  assert.equal(trigger.attrs.get('aria-expanded'), 'false');
  pending[0].resolve([]); await flush();
});

test('switching conversation cancels stale files and callbacks; closing restores collapsed state', async t => {
  const {work, open, body, pending, dock, trigger, downloads} = environment(t);
  open();
  const second = {chatId:'b', requests:new Map(),workers:new Map()};
  work.sync(second, '');
  assert(!dock.open);
  open();
  assert.deepEqual(pending.map(p => p.id), ['a','b']);
  pending[1].resolve([{id:'b1',chat_id:'b',name:'result.csv'}]);
  await flush();
  pending[0].resolve([{id:'a1',chat_id:'a',name:'other.csv'}]);
  await flush();
  const file = body.find('zv-output');
  assert.equal(file.title, 'result.csv');
  await file.onclick();
  assert.deepEqual(downloads, ['b1']);
  dock.events.cancel({preventDefault(){}});
  assert(!dock.open);
  assert.equal(trigger.attrs.get('aria-expanded'),'false');
  assert(!body.find('zv-output'));
  await file.onclick();
  assert.deepEqual(downloads, ['b1']);
});

test('new delivery refreshes only the open tray, preserves focus, and discards old replies', async t => {
  const {work, open, owner, body, pending, dock, downloads} = environment(t);
  const version = n => ({id:'v' + n, chat_id:'a', name:'draft ' + n, series_id:'doc', revision:n});
  work.refresh(owner);
  await flush();
  assert.equal(pending.length, 0);
  open();
  pending[0].resolve([version(1)]);
  await flush();
  const original = body.find('zv-output');
  document.activeElement = original;
  work.refresh({chatId:'b'});
  await flush();
  assert.equal(pending.length, 1);
  work.refresh(owner);
  work.refresh(owner);
  await flush();
  assert.equal(pending.length, 2);
  assert.equal(body.find('zv-output'), original);
  work.refresh(owner);
  await flush();
  pending[2].resolve([version(3)]);
  await flush();
  pending[1].resolve([version(2)]);
  await flush();
  const current = body.find('zv-output');
  assert.equal(current.title, 'draft 3');
  assert(current.focused);
  await original.onclick();
  assert.deepEqual(downloads, []);
  await current.onclick();
  assert.deepEqual(downloads, ['v3']);
  work.refresh(owner);
  dock.events.cancel({preventDefault(){}});
  await flush();
  assert.equal(pending.length, 3);
});

// Run the real adapter IIFE, including RPC selection, the SSE snapshot and timers.
// No extracted implementation or alternate routing logic, no live model or server.
async function renderer({slow, fail, creating, shell, delivery} = {}) {
  const owners = [], events = [], streams = new Map(), posts = [], reads = [], timers = new Set();
  const chats = ['a','c','d'].map(id => ({id, title:id, bot_id:'bot_' + id, preview:'hi'}));
  const bots = [...chats.map(c => ({id:c.bot_id, name:c.title})), {id:'bot_b',name:'b'}];
  const storage = {getItem:() => 'fixture', setItem() {}};
  let resume, create;
  const gate = new Promise(resolve => { resume = resolve; });
  const created = new Promise(resolve => { create = resolve; });
  class Stream {
    static OPEN = 1;
    constructor(url) {
      const id = url.pathname.split('/')[3];
      this.readyState = 1;
      if (!id) return;
      streams.set(id, this);
      setImmediate(() => {
        if (this.readyState !== 1) return;
        this.emit({type:'snapshot', activity:'idle', workers:[],
          messages:[{id:'m-' + id, role:'assistant', text:id, status:'completed'}],
          requests:id === 'a' ? [{type:'Approval', id:'pending-a', data:{title:'fixture'}}] : []});
      });
    }
    emit(data) { this.onmessage({data:JSON.stringify(data)}); }
    close() { this.readyState = 2; }
  }
  const window = {addEventListener() {}, ZivoraWorkspace:{
    mount:() => ({sync:current => owners.push(current?.chatId ?? null)})}};
  const document = {hidden:true, body:{}, documentElement:{dataset:{}},
    querySelector:q => q.startsWith('meta') ? {content:''} : null, querySelectorAll:() => [],
    getElementById:() => null, addEventListener() {}};
  const context = {
    window, document, location:new URL('https://example.invalid/grok/'),
    sessionStorage:storage, localStorage:storage, MutationObserver:class {observe(){} disconnect(){}},
    EventSource:Stream, URL, URLSearchParams, Headers, FormData, AbortSignal, performance, queueMicrotask,
    setInterval() {}, setTimeout(fn, ms) {
      if ((ms === 400 || ms === 800) && fail) {queueMicrotask(fn); return;}
      const token = {fn,ms}; timers.add(token); return token;
    }, clearTimeout:token => timers.delete(token),
    fetch:async (url, options) => {
      const p = url.pathname;
      if (options.method === 'POST') posts.push(p); else reads.push(p);
      let data;
      if (p === '/api/me') data = {user:{id:'test'}};
      else if (p === '/api/bots') data = {bots};
      else if (p === '/api/chats' && options.method === 'POST') {
        const ordinal = posts.filter(p => p === '/api/chats').length;
        if (creating) await created;
        data = {id:ordinal === 1 ? 'b' : 'b' + ordinal,title:'b',bot_id:'bot_b'};
      } else if (p === '/api/chats') data = {chats};
      else if (p === '/api/routines') data = {routines:[]};
      else if (p === '/api/library') {
        shell?.scopes.push(url.searchParams.get('chat_id'));
        data = {artifacts:shell?.library || []};
      } else if (p.startsWith('/api/uploads/') && shell) {
        if (shell.unavailable) return {ok:false, status:404};
        return {ok:true, status:200, blob:async () => new Blob(['fixture'])};
      }
      else if (p.startsWith('/api/control/status/')) {
        const id = p.split('/').pop();
        if (id === slow) await gate;
        if (id === fail) throw new Error('device status offline');
        data = {available:true, browser:'ready'};
      } else if (p.endsWith('/messages')) {
        if (delivery) await delivery(p, JSON.parse(options.body).text);
        data = {message_id:'sent-' + posts.length};
      } else if (p.endsWith('/status')) data = {activity:delivery ? 'running' : 'idle'};
      else if (p.endsWith('/stop')) data = {ok:true};
      else if (p.includes('/requests/')) data = {ok:true};
      else throw new Error('unexpected fixture path: ' + p);
      return {ok:true, status:200, json:async () => data};
    },
  };
  if (shell) {
    shell.document = document;
    Object.assign(context, {CSS:{escape:String}, innerWidth:1280, innerHeight:800});
    context.Date = class extends Date { static now() {return shell.now;} };
    Object.assign(document, {
      body:shell.body, baseURI:context.location.href,
      createElement:shell.createElement,
      querySelector:q => q.startsWith('meta') ? {content:''} : shell.query(q),
    });
    window.matchMedia = () => ({matches:true,addEventListener() {}});
    require('node:vm').runInNewContext(readFileSync(path.join(web,'grok/zivora-workspace.js'),'utf8'), context);
  }
  require('node:vm').runInNewContext(readFileSync(path.join(web,'grok/orca-adapter.js'),'utf8'), context);
  const api = window.orcaRenderer;
  api.subscribe(event => events.push(event));
  await api.rpc.listAgents();
  const open = id => api.rpc.openAgentTail({id});
  const tick = ms => {
    const token = [...timers].find(t => t.ms === ms);
    assert(token, 'missing scheduled timer ' + ms);
    timers.delete(token);
    token.fn();
  };
  return {api,open,owners,events,streams,posts,reads,resume,create,tick,debug:window.__orcaDebug};
}

test('real adapter: an empty assistant immediately releases A and preserves its pending approval', async () => {
  const {api, open, streams, owners, posts} = await renderer();
  const first = await open('a');
  assert(first.entries.some(row => row.requestId === 'pending-a'));
  const old = streams.get('a');
  const empty = open('bot_b');
  assert.equal(api.activeChat()?.id ?? null, null);
  assert.equal(owners.at(-1), null);
  assert.equal(old.readyState, 2);
  assert.equal((await empty).entries.length, 0);
  old.emit({type:'request', request:{type:'Approval', id:'late',data:{}}});
  assert.equal(owners.at(-1), null);
  const stale = await api.rpc.respondToRequest({requestId:'pending-a', decision:'approve'});
  assert.equal(stale.ok, false);
  assert.deepEqual(posts, []);
  const back = await open('a');
  assert(back.entries.some(row => row.requestId === 'pending-a'));
  const answer = await api.rpc.respondToRequest({requestId:'pending-a', decision:'deny'});
  assert.equal(answer.ok, true);
  assert.deepEqual(posts, ['/api/chats/a/requests/pending-a']);
});

test('real adapter: late C device data cannot displace D or publish a stale computer', async () => {
  const {api,open,owners,events,resume} = await renderer({slow:'c'});
  const older = open('c');
  const newer = open('d');
  await newer;
  resume();
  const stale = await older;
  await flush();
  assert.equal(api.activeChat().id,'d');
  assert.equal(owners.at(-1),'d');
  assert.equal(stale.entries.length,0);
  assert.deepEqual(events.filter(e => e.family === 'forever-box').map(e => e.payload.agentId), ['d']);
});

test('real adapter: a failed computer check never blocks chat or invents a connected device', async () => {
  const {api,open,events} = await renderer({fail:'c'});
  const result = await open('c');
  await flush();
  assert.equal(api.activeChat()?.id, 'c');
  assert(result.entries.some(row => row.id === 'm-c'));
  assert(!events.some(e => e.family === 'forever-box' && e.payload.state === 'running'));
});

test('real adapter: a deferred stream resync cannot resurrect a chat behind an empty bot', async () => {
  const {open,api,streams,tick} = await renderer();
  await open('c');
  const old = streams.get('c');
  old.emit({type:'turn',state:'running'});
  old.emit({type:'turn',state:'idle'});
  tick(1200);
  await open('bot_b');
  tick(400);
  await flush();
  assert.equal(api.activeChat()?.id ?? null,null);
  assert.equal(streams.get('c'),old);
});

test('real adapter: first message goes to its own bot without reclaiming the new selection', async () => {
  const {api,open,create,posts} = await renderer({creating:true});
  await open('bot_b');
  const send = api.rpc.sendPrompt({agentId:'bot_b',clientNonce:'nonce',prompt:'hi'});
  await flush();
  await open('d');
  create();
  assert.equal((await send).accepted, true);
  assert.equal(api.activeChat().id,'d');
  assert.deepEqual(posts,['/api/chats','/api/chats/b/messages']);
});

test('real adapter: a queued tail read cannot expose an old approval in a new selection', async () => {
  const {api,open,debug} = await renderer();
  await open('a');
  assert.equal(debug.pending().length,1);
  const queued = api.rpc.getAgentTranscriptTail({id:'a'});
  await open('bot_b');
  assert.equal((await queued).entries.length,0);
  assert.equal(debug.pending().length,0);
});

function desktop() {
  const body = new Element('body'), main = new Element('main'), header = new Element('div');
  const saved = [];
  const identity = new Element('div'), dock = new Element('div'), row = new Element('div');
  header.className = 'sand-chat-header';
  body.append(main); main.append(header, row, dock); header.append(identity);
  row.click = () => assert.fail('navigation must never execute a request');
  row.getBoundingClientRect = () => ({top:-160, bottom:-20});
  const rows = new Map([['pending-a',row]]);
  const query = q => q === '.sand-chat-header__identity-row' ? identity :
    q.includes('.sand-chat-input-dock') && q.includes('.zivora-tide') ? dock.find('zivora-tide') ?? null :
    q.includes('.sand-chat-input-dock') ? dock : q.startsWith('main.sand-chat') ? main :
    [...rows].find(([id]) => q.includes('"' + id + '@'))?.[1] ?? null;
  main.querySelector = query;
  main.isConnected = true;
  main.querySelectorAll = selector => {
    const id = selector.match(/^\[data-row-key\^="(file-[\w-]+)@"\], \[data-entry-id="\1"\]$/)?.[1];
    return id ? main.children.filter(r => r.dataset.rowKey?.startsWith(id + '@') || r.dataset.entryId === id) : [];
  };
  dock.querySelector = q => q === '.zivora-tide' ? dock.find('zivora-tide') ?? null : null;
  dock.prepend = el => {el.parentElement = dock; dock.children.unshift(el);};
  function createElement(tag) {
    const el = new Element(tag);
    if (tag === 'a') el.click = () => {
      assert(el.href.startsWith('blob:'));
      saved.push(el.download);
      URL.revokeObjectURL(el.href);
    };
    Object.defineProperties(el, {
      firstChild:{get:() => el.children[0]}, lastChild:{get:() => el.children.at(-1)},
    });
    el.remove = () => {
      const parent = el.parentElement;
      if (!parent) return;
      parent.children = parent.children.filter(item => item !== el);
      el.parentElement = null;
    };
    return el;
  }
  return {body,main,dock,row,rows,query,createElement,saved,scopes:[],library:[],now:1_770_000_000_000};
}

test('Desktop work: one native button focuses the original offscreen decision without opening tools', async () => {
  const shell = desktop();
  const {open,streams,reads,posts,debug} = await renderer({shell});
  const snapshot = await open('a');
  assert(snapshot.entries.some(entry => entry.requestId === 'pending-a'));
  const line = shell.dock.find('zivora-tide');
  const action = line.find('zv-request-link');
  assert(action && action.tag === 'button' && action.type === 'button');
  assert.equal(action.textContent, '查看请求');
  assert.equal(line.firstChild.attrs.get('role'),'status');
  assert.equal(line.firstChild.textContent,'等你确认');
  const before = reads.length;
  action.onclick();
  assert(shell.row.focused && shell.row.scrolled);
  assert(!shell.body.find('orca-dock').open);
  assert.equal(shell.body.find('orca-tools').attrs.get('aria-expanded'),'false');
  assert.equal(debug.pending().length,1);
  await flush();
  assert.equal(reads.length,before);
  assert.deepEqual(posts,[]);
  // A second request must not add another control or overwrite the counter.
  streams.get('a').emit({type:'request',request:{id:'q2',type:'AskUser',data:{question:'PRIVATE'}}});
  assert.equal(line.children[1].textContent,'· 2 项');
  assert.equal(line.children.filter(item => item.tag === 'button').length,1);
  assert.equal(line.find('zv-request-link'), action);
  assert(!line.children.some(item => item.textContent.includes('PRIVATE')));
});

test('Desktop work: no recycled, closed, hidden or previous-chat target can be activated', async () => {
  const shell = desktop();
  const {open,streams,posts} = await renderer({shell});
  await open('a');
  const old = shell.dock.find('zv-request-link');
  assert(old);
  shell.rows.delete('pending-a'); // Renderer recycled the row before the click.
  old.onclick();
  assert(!shell.row.focused);
  const request = {type:'AskUser',id:'q2',data:{question:'PRIVATE'}};
  const stream = streams.get('a');
  stream.emit({type:'request',request});
  assert(!shell.dock.find('zv-request-link'));
  const other = new Element('div');
  shell.main.append(other);
  shell.rows.set('q2',other);
  other.closest = () => shell.main; // inert subtree
  stream.emit({type:'request',request});
  assert(!shell.dock.find('zv-request-link'));
  other.closest = () => null;
  stream.emit({type:'request',request});
  const fresh = shell.dock.find('zv-request-link');
  assert(fresh);
  old.onclick();
  assert(!other.focused);
  stream.emit({type:'request_closed',id:'q2'});
  fresh.onclick();
  assert(!other.focused);
  assert(!shell.dock.find('zv-request-link'));
  shell.rows.set('pending-a',shell.row);
  stream.emit({type:'request',request:{type:'Approval',id:'pending-a',data:{}}});
  const previous = shell.dock.find('zv-request-link');
  assert(previous);
  await open('bot_b');
  previous.onclick();
  assert(!shell.dock.find('zv-request-link'));
  assert(!shell.row.focused);
  assert.deepEqual(posts,[]);
});

test('Desktop work: known approval deadlines and disconnection withdraw navigation, never decide', async () => {
  const shell = desktop();
  const {open,streams,tick,posts} = await renderer({shell});
  await open('a');
  const stream = streams.get('a');
  stream.emit({type:'request',request:{type:'Approval',id:'pending-a',
    data:{detail:{expires_at:(shell.now + 5000) / 1000}}}});
  const old = shell.dock.find('zv-request-link');
  assert(old);
  shell.now += 5001;
  old.onclick();
  assert(!shell.row.focused);
  tick(5001);
  assert(!shell.dock.find('zv-request-link'));
  stream.emit({type:'request',request:{type:'AskForm',id:'pending-a',sensitive:true,data:{title:'PRIVATE'}}});
  const current = shell.dock.find('zv-request-link');
  assert(current);
  stream.readyState = 0;
  current.onclick();
  assert(!shell.row.focused);
  stream.onerror({});
  assert(!shell.dock.find('zv-request-link'));
  assert.deepEqual(posts,[]);
});

// These use both production IIFEs, the existing chat-scoped library and the
// adapter's actual download path. The renderer DOM is a contract double only.
function delivery(n, overrides = {}) {
  return {id:'v' + n, name:'计划' + n + '.csv', mime:'text/csv', size:2048, chat_id:'c',
    series_id:'doc', revision:n, created_at:n, ...overrides};
}
async function openResults(shell) {
  shell.body.find('orca-tools').onclick();
  await flush();
  return shell.body.find('orca-dock');
}
function nativeFile(shell, file) {
  const row = new Element('div'), card = new Element('article');
  const button = new Element('button'), title = new Element('bdi'), download = new Element('button');
  const clicks = [];
  row.dataset.rowKey = 'file-' + file.id + '@8';
  shell.main.append(row); row.append(card); card.append(download, button); button.append(title);
  row.querySelectorAll = q => q === 'article.sand-file-card' ? [card] : [];
  card.closest = q => q === '[data-row-key], [data-entry-id]' ? row : null;
  card.querySelectorAll = q => q === 'button[type="button"] > bdi[title]' ? [title] : [];
  title.title = file.name;
  button.getClientRects = () => [{}];
  button.click = () => {
    assert(!shell.body.find('orca-dock').open, 'release modal inertness before native preview');
    clicks.push(file.id);
  };
  download.click = () => assert.fail('never target a generic row button');
  return {row,card,button,title,clicks};
}

test('Desktop result: exact scoped series, lazy real revisions and actual adapter download IDs', async () => {
  const shell = desktop();
  const doc = delivery(4);
  shell.library = [delivery(1,{pinned:true,created_at:99}), doc, delivery(2), delivery(2),
    delivery(3,{chat_id:'a'}), delivery(5,{chat_id:null}), delivery(9,{id:'bad/file'}),
    delivery(0,{revision:null})];
  const {open, reads, posts} = await renderer({shell});
  const snapshot = await open('c');
  assert.equal(snapshot.entries.filter(e => e.id === 'file-v2').length, 1);
  assert.deepEqual(shell.scopes, ['c']);
  const tray = await openResults(shell);
  assert.deepEqual(shell.scopes, ['c','c']);
  const card = tray.find('zv-output');
  assert.equal(card.tag,'article');
  assert.equal(card.parentElement.children.length,1);
  const info = card.find('zv-output-info');
  assert.equal(info.children[0].textContent, doc.name);
  assert.equal(info.children[1].textContent,'第 4 版 · CSV · 2 KB');
  assert(!card.find('zv-preview'));
  assert.equal(card.find('zv-preview-note').textContent,'暂无法预览');
  const history = card.find('zv-history');
  const list = history.find('zv-versions');
  assert.equal(history.children[0].textContent,'历史版本（2）');
  assert(!history.open && !list.children.length);
  history.open = true; history.ontoggle();
  assert.deepEqual(list.children.map(el => el.children[1].textContent), ['计划2.csv','计划1.csv']);
  assert.deepEqual(reads.filter(p => p.startsWith('/api/uploads/')), []);
  await card.find('zv-download').onclick();
  await list.children[1].find('zv-download').onclick();
  assert.deepEqual(reads.filter(p => p.startsWith('/api/uploads/')), ['/api/uploads/v4','/api/uploads/v1']);
  assert.deepEqual(shell.saved,['计划4.csv','计划1.csv']);
  assert.deepEqual(posts,[]);
});

test('Desktop result: identical names or legacy IDs do not imply a history', async () => {
  const shell = desktop();
  const name = '同名文件.csv';
  shell.library = [delivery(7, {name}), delivery(1, {name,id:'doc',series_id:null}),
    delivery(2,{name,series_id:'  '}), delivery(4,{name,id:'conflictA'}), delivery(4,{name,id:'conflictB'})];
  const {open} = await renderer({shell});
  await open('c');
  const tray = await openResults(shell);
  assert.equal(tray.find('zv-output').parentElement.children.length,3);
  assert(!tray.find('zv-history'));
  for (const item of tray.find('zv-output').parentElement.children) {
    assert.equal(item.find('zv-output-info').children[0].textContent, name);
  }
});

test('Desktop result: a unique native title opens once, never the sibling download, even after duplicate SSE', async () => {
  const shell = desktop(), doc = delivery(2);
  shell.library = [doc];
  const native = nativeFile(shell,doc);
  const {open, streams, events, reads, posts} = await renderer({shell});
  await open('c');
  streams.get('c').emit({type:'message',message:{id:'m1',kind:'openmuse.file',role:'custom',data:doc}});
  streams.get('c').emit({type:'message',message:{id:'m2',role:'assistant',text:'完成',status:'completed',files:[doc]}});
  const transcript = events.filter(e => e.family === 'transcript').at(-1).payload.entries;
  assert.deepEqual(Array.from(transcript.filter(e => e.message?.type === 'attachment'), e => e.id), ['file-v2']);
  const tray = await openResults(shell);
  assert(!tray.find('zv-preview-note'));
  const control = tray.find('zv-preview');
  assert.equal(control.textContent,'打开');
  const before = reads.length;
  control.onclick(); control.onclick();
  assert.deepEqual(native.clicks,['v2']);
  assert.equal(reads.length,before);
  assert.deepEqual(posts,[]);
  assert.deepEqual(shell.saved,[]);
});

test('Desktop result: grouped, hidden, disabled, mismatched, duplicate and recycled rows fail closed', async () => {
  const shell = desktop(), doc = delivery(2);
  shell.library = [doc];
  const native = nativeFile(shell,doc);
  const {open, streams, posts} = await renderer({shell});
  await open('c');
  const tray = await openResults(shell);
  // Drive a distinct activity transition each time so the real adapter syncs the panel.
  let streaming = false;
  const paint = () => {
    streaming = !streaming;
    streams.get('c').emit(streaming ? {type:'message',message:{id:'reply',role:'assistant',text:'…',status:'in_progress'}} :
      {type:'thinking'});
  };
  const stale = tray.find('zv-preview');
  assert(stale);
  native.row.dataset.rowKey = 'file-v2@8:attachment-group';
  stale.onclick();
  assert(tray.open && tray.find('zv-preview-note'));
  native.row.dataset.rowKey = 'file-v2@8';
  native.button.closest = () => native.row;
  paint();
  assert(!tray.find('zv-preview'));
  native.button.closest = () => null;
  native.button.checkVisibility = () => false;
  paint();
  assert(!tray.find('zv-preview'));
  native.button.checkVisibility = () => true;
  native.button.disabled = true;
  paint();
  assert(!tray.find('zv-preview'));
  native.button.disabled = false;
  native.title.title = 'wrong.csv';
  paint();
  assert(!tray.find('zv-preview'));
  native.title.title = doc.name;
  const copy = nativeFile(shell,doc);
  paint();
  assert(!tray.find('zv-preview'));
  copy.row.dataset.rowKey = 'file-v3@9';
  delete native.row.dataset.rowKey;
  native.row.dataset.entryId = 'file-v2';
  paint();
  const fresh = tray.find('zv-preview');
  assert(fresh);
  stale.onclick();
  assert(tray.open);
  tray.close = () => { tray.open = false; native.row.dataset.entryId = 'file-v9'; };
  fresh.onclick(); // Recycled during modal release.
  assert.deepEqual(native.clicks,[]);
  assert.deepEqual(copy.clicks,[]);
  assert.deepEqual(posts,[]);
});

test('Desktop result: delivery refresh keeps expanded history and focus, stale actions cannot cross chats', async () => {
  const shell = desktop();
  const current = delivery(2);
  shell.library = [current,delivery(1)];
  const native = nativeFile(shell,current);
  const {open, streams, posts, reads} = await renderer({shell});
  await open('c');
  const tray = await openResults(shell);
  const details = tray.find('zv-history');
  details.open = true; details.ontoggle();
  const staleOpen = tray.find('zv-preview'), staleSave = tray.find('zv-download');
  const old = details.find('zv-download');
  shell.document.activeElement = old;
  const fresh = delivery(3);
  shell.library.push(fresh);
  const stream = streams.get('c');
  stream.emit({type:'message',message:{id:'x',role:'custom',kind:'openmuse.file',data:fresh}});
  stream.emit({type:'message',message:{id:'y',role:'assistant',text:'完成',status:'completed',files:[fresh]}});
  await flush();
  assert.deepEqual(shell.scopes,['c','c','c']);
  assert(tray.find('zv-history').open);
  assert(tray.find('zv-versions').children[1].find('zv-download').focused);
  assert(!tray.find('zv-preview'));
  staleOpen.onclick(); await old.onclick(); await staleSave.onclick();
  const save = tray.find('zv-download');
  await open('bot_b');
  assert(!tray.open);
  await save.onclick();
  assert.deepEqual(reads.filter(p => p.startsWith('/api/uploads/')),[]);
  assert.deepEqual(native.clicks,[]);
  assert.deepEqual(posts,[]);
});

test('Desktop result: failure is visible and retries use only the chosen file once', async () => {
  const shell = desktop();
  shell.library = [delivery(1)];
  const {open, reads} = await renderer({shell});
  await open('c');
  const tray = await openResults(shell);
  const save = tray.find('zv-download');
  shell.unavailable = true;
  await save.onclick();
  assert(!save.disabled);
  assert.equal(tray.find('zv-work-hint').textContent,'没能下载，请重试。');
  shell.unavailable = false;
  await Promise.all([save.onclick(), save.onclick()]);
  assert.equal(tray.find('zv-work-hint').textContent,'');
  assert.deepEqual(reads.filter(p => p.startsWith('/api/uploads/')),['/api/uploads/v1','/api/uploads/v1']);
  assert.deepEqual(shell.saved,['计划1.csv']);
});

test('first send: one creation, same chat and ordered delivery even across a roster refresh', async () => {
  let release;
  const gate = new Promise(resolve => {release = resolve;});
  const sent = [];
  const {api, open, create, posts} = await renderer({creating:true, delivery:async (p, text) => {
    sent.push(text);
    if (text === 'original') await gate;
  }});
  await open('bot_b');
  const send = (clientNonce,prompt) => api.rpc.sendPrompt({agentId:'bot_b',clientNonce,prompt});
  const first = send('1','original');
  const echo = send('1','original');
  await flush();
  await api.rpc.listAgents();
  const second = send('2','correction');
  await flush();
  create();
  await flush(); await flush();
  const before = sent.slice();
  release();
  await Promise.all([first,echo,second]);
  assert.deepEqual(posts, ['/api/chats','/api/chats/b/messages','/api/chats/b/messages']);
  assert.deepEqual(before,['original']);
  assert.deepEqual(sent,['original','correction']);
  assert.equal(api.activeChat().id,'b');
});

test('first send: stop during creation cancels queued work, not an explicit restart or another chat', async () => {
  const sent = [];
  const {api, open, create, posts} = await renderer({creating:true, delivery:(p, text) => sent.push(text)});
  await open('bot_b');
  const send = (clientNonce,prompt) => api.rpc.sendPrompt({agentId:'bot_b',clientNonce,prompt});
  const first = send('1','original');
  await flush();
  const second = send('2','correction');
  await flush();
  const stop = api.rpc.interruptAgentRun({agentId:'bot_b'});
  const third = send('3','restart');
  await open('d');
  const other = await api.rpc.sendPrompt({agentId:'d',clientNonce:'4',prompt:'aside'});
  assert.equal(other.accepted,true);
  create();
  const [one,two,,three] = await Promise.all([first,second,stop,third]);
  assert.deepEqual([one.status,two.status,three.status], ['cancelled','cancelled','accepted']);
  assert.equal((await send('1','original')).accepted,false);
  assert.deepEqual(posts, ['/api/chats','/api/chats/d/messages','/api/chats/b/messages']);
  assert.deepEqual(sent,['aside','restart']);
  assert.equal(api.activeChat().id,'d');
});

test('first send: stop immediately, no phantom chat or late message, new nonce can start normally', async () => {
  const {api,open,posts} = await renderer();
  await open('bot_b');
  const first = api.rpc.sendPrompt({agentId:'bot_b',clientNonce:'1',prompt:'discard'});
  await api.rpc.interruptAgentRun({agentId:'bot_b'});
  assert.equal((await first).accepted, false);
  assert.deepEqual(posts, []);
  await api.rpc.sendPrompt({agentId:'bot_b',clientNonce:'2',prompt:'start'});
  assert.deepEqual(posts, ['/api/chats','/api/chats/b/messages']);
});

test('first send: stop after dispatch is ordered after the pending POST and before restart', async () => {
  let release;
  const gate = new Promise(resolve => {release=resolve;});
  const {api,open,posts} = await renderer({delivery:async (p,text)=>{ if (text === 'start') await gate; }});
  await open('bot_b');
  const send = (clientNonce,prompt) => api.rpc.sendPrompt({agentId:'bot_b',clientNonce,prompt});
  const first = send('1','start');
  await flush(); await flush();
  assert.equal(posts.at(-1),'/api/chats/b/messages');
  const stale = send('2','obsolete');
  const stop = api.rpc.interruptAgentRun({agentId:'bot_b'});
  const restart = send('3','restart');
  await flush();
  const paused=posts.slice();
  release();
  await Promise.all([first,stale,stop,restart]);
  assert.deepEqual(paused,['/api/chats','/api/chats/b/messages']);
  assert.deepEqual(posts,['/api/chats','/api/chats/b/messages','/api/chats/b/stop','/api/chats/b/messages']);
});

test('first send: a stale or unknown stop never touches a different or idle job', async () => {
  const {api,open,posts,reads} = await renderer();
  await open('d');
  await api.rpc.interruptAgentRun({agentId:'missing'});
  await api.rpc.interruptAgentRun({agentId:'bot_b'});
  await api.rpc.interruptAgentRun({agentId:'d'});
  assert.deepEqual(posts,[]);
  assert.deepEqual(reads.filter(p => p.endsWith('/status')), ['/api/chats/d/status']);
  assert.equal(api.activeChat().id,'d');
});

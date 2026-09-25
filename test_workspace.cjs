'use strict';
// Pure VM projection tests. Fixtures contain no company data and no backend runs.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, 'dist/workspace.js'), 'utf8');

function load(document) {
  const window = {OfficeBoss: {pools: state => ({business: state.testDecisions || []})}};
  vm.runInNewContext(source, {window, document, console}, {filename: 'workspace.js'});
  return window.OfficeWorkspace;
}
function state(overrides = {}) {
  return Object.assign({
    now: '2026-09-26T08:30:00+08:00',
    company: {company_name: '虚构联调公司'}, roles: [{id: 'research', name: '虚构研发岗'}],
    tasks: [], meetings: [], organizer: {contacts: [], todos: []},
    operations: {items: []}, engine: {}, settings: {enabled: false}
  }, overrides);
}
function task(id, status, extra = {}) {
  return Object.assign({id, title: id, status, role: 'research', kind: 'work',
    created_at: '2026-09-20T08:00:00+08:00', updated_at: '2026-09-25T08:00:00+08:00'}, extra);
}
function documents(html) {
  return [...html.matchAll(/class="ws-doc"[^>]*>[\s\S]*?<strong>([^<]*)<\/strong>/g)].map(m => m[1]);
}

test('a real meeting root remains in the active task filter and counter', () => {
  const ui = load();
  ui.click({dataset: {wsTasks: 'active'}});
  const html = ui.today(state({tasks: [task('正在进行的虚构会议', 'meeting'), task('已完成样例', 'completed')]}));
  assert.match(html, /data-task="正在进行的虚构会议"/);
  assert.doesNotMatch(html, /data-task="已完成样例"/);
  assert.match(html, /<strong>1<\/strong><span>团队推进中<\/span>/);
  assert.match(html, /(?:会议|开会)中/);
});

test('recent deliveries are ranked by actual update time rather than task creation order', () => {
  const ui = load();
  const html = ui.today(state({tasks: [
    task('较新建立但早交付', 'completed', {updated_at: '2026-09-20T12:00:00+08:00', result: {report: '虚构文稿一'}}),
    task('第二近交付', 'completed', {updated_at: '2026-09-25T12:00:00+08:00', result: {report: '虚构文稿二'}}),
    task('旧任务今天交付', 'completed', {created_at: '2026-09-01T12:00:00+08:00', updated_at: '2026-09-26T08:00:00+08:00', result: {report: '虚构文稿三'}}),
    task('子任务不作老板交付', 'completed', {parent_id: 'parent', updated_at: '2026-09-26T08:20:00+08:00', result: {report: '内部子文稿'}})
  ]}));
  assert.deepEqual(documents(html), ['旧任务今天交付', '第二近交付']);
});

test('task, customer and decision strings cannot create HTML or attribute handlers', () => {
  const ui = load();
  const malicious = '"><svg/onload=alert(1)>';
  const html = ui.today(state({
    tasks: [task(malicious, 'running', {title: '<script>attack()</script>', source: malicious})],
    organizer: {contacts: [{id: malicious, name: malicious, company: '<img src=x onerror=attack()>', tags: '朋友'}], todos: []},
    testDecisions: [{id: malicious, title: malicious, owner: malicious, category: 'information'}]
  }));
  assert.doesNotMatch(html, /<script>|<svg\/onload|<img src=x onerror/);
  assert.match(html, /&lt;script&gt;attack\(\)&lt;\/script&gt;/);
  assert.match(html, /data-task="&quot;&gt;&lt;svg\/onload=alert\(1\)&gt;"/);
});

test('empty business state remains honestly empty without invented contacts, reports or money', () => {
  const html = load().today(state());
  assert.match(html, /0 份档案/);
  assert.match(html, /暂无交付文稿/);
  assert.match(html, /当前筛选下没有任务/);
  assert.match(html, /暂无需要你决定的业务事项/);
  assert.doesNotMatch(html, /(?:¥|￥|\$)\s*\d|\d[,.\d]*\s*万元|data-task="[^"]+"|class="ws-doc"/);
});

test('review filtering uses the operation result state and hides unrelated completed work', () => {
  const ui = load();
  ui.click({dataset: {wsTasks: 'review'}});
  const html = ui.today(state({tasks: [task('awaiting', 'completed'), task('other', 'completed')], operations: {items: [{task_id: 'awaiting', status: 'awaiting_review'}]}}));
  assert.match(html, /data-task="awaiting"/);
  assert.doesNotMatch(html, /data-task="other"/);
  assert.match(html, /待验收/);
});

test('contact filters and search operate only on current non-deleted records', () => {
  const ui = load();
  ui.click({dataset: {wsContacts: 'friends'}});
  ui.submit({id: 'ws-contact-search', querySelector: () => ({value: 'ALPHA'})});
  const html = ui.today(state({organizer: {contacts: [
    {id: 'a', name: 'Alpha 朋友', tags: '朋友'}, {id: 'b', name: 'Alpha 客户', tags: '客户'},
    {id: 'c', name: 'Beta 朋友', tags: '朋友'}, {id: 'd', name: 'Alpha 已删除', tags: '朋友', deleted_at: '2026-09-01'}
  ], todos: []}}));
  assert.match(html, /Alpha 朋友/);
  assert.doesNotMatch(html, /Alpha 客户|Beta 朋友|Alpha 已删除/);
});

function mockDocument() {
  const schedule = {innerHTML: '', removed: false, remove() {this.removed = true;}};
  const classes = new Set(['workspace-ui']);
  const head = {querySelector: name => name === '.ws-schedule' ? schedule : null, prepend() {}};
  const dialog = {open: true, innerHTML: 'private dialog content', close() {this.open = false;}};
  const detailBody = {textContent: 'private dialog content'};
  const body = {dataset: {view: 'today'}, classList: {add: s => classes.add(s), remove: s => classes.delete(s)}};
  const document = {
    body,
    getElementById: name => name === 'detail-body' ? detailBody : name.endsWith('-dialog') ? dialog : null,
    querySelector: name => name === 'main>header' ? head : name === '.ws-schedule' ? schedule : name.includes('dialog') ? dialog : null,
    querySelectorAll: name => name.includes('ws-schedule') ? [schedule] : name.includes('dialog') ? [dialog] : [],
    createElement: () => schedule
  };
  return {document, schedule, dialog, detailBody, classes};
}

test('schedule compares calendar days in Shanghai across UTC midnight', () => {
  const dom = mockDocument();
  const ui = load(dom.document);
  ui.shell(state({now: '2026-09-25T16:30:00Z', meetings: [
    {title: '上海当天会议', scheduled_start_at: '2026-09-25T17:00:00Z'},
    {title: '上海昨天会议', scheduled_start_at: '2026-09-25T15:00:00Z'},
    {title: '日期坏记录', scheduled_start_at: 'invalid'}
  ]}), 'today');
  assert.match(dom.schedule.innerHTML, /上海当天会议/);
  assert.doesNotMatch(dom.schedule.innerHTML, /上海昨天会议|日期坏记录/);
});

test('clearShell removes private schedule before another account renders', () => {
  const dom = mockDocument();
  const ui = load(dom.document);
  assert.equal(typeof ui.clearShell, 'function');
  ui.clearShell();
  assert.equal(dom.schedule.removed, true);
  assert.equal(dom.dialog.open, false);
  assert.equal(dom.detailBody.textContent, '');
});

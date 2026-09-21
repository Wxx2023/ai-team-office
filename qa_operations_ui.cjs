// Synthetic rendering fixture only: no application data or write API is used.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {chromium} = require('playwright');
const {browserPath} = require('./qa_environment.cjs');

const moduleFile = path.join(__dirname, 'dist/operations.js');
const script = fs.readFileSync(moduleFile, 'utf8');
const context = {window: {}};
vm.runInNewContext(script, context);
const view = context.window.OfficeOperations;
const roles = [
  {id: 'chief', name: 'AI 幕僚长', job: '拆解目标、组织协作并追踪交付。'},
  {id: 'research', name: '研发 AI', job: '查找研究来源、识别验证缺口。'},
  {id: 'sales', name: '销售 AI', job: '整理客户需求与内部销售材料。'}
];
const statuses = ['queued', 'running', 'waiting_input', 'awaiting_review', 'accepted', 'failed', 'cancelled'];
const fixture = {
  roles,
  operations: {
    items: statuses.map((status, index) => ({
      id: `operation-${index}`, task_id: `task-${index}`, title: ['样品验证资料准备', '电气防护行业资料学习', '客户应用条件核对', '研发验证计划审阅', '已完成的内部资料归档', '资料检索需补充', '已取消的重复整理'][index],
      owner: roles[index % roles.length].id, owner_name: roles[index % roles.length].name,
      priority: index === 2 ? 'high' : 'normal', status, due_at: '2026-09-25T17:00:00+08:00',
      deliverable: '一份注明来源的内部资料清单，包含已知事实和资料缺口。',
      acceptance: '每项结论可追溯；未验证的参数单独标明；提出可执行的下一步。',
      source_approval: index === 0 ? 'approval-0' : null,
      overdue: index === 2,
      result_hash: `fixture-version-${index}`,
      review_note: index === 2 ? '缺少目标应用温度和安装空间信息，待补充后继续。' : ''
    })),
    counts: {total: 7, queued: 1, running: 1, waiting_input: 1, awaiting_review: 1, accepted: 1, failed: 1, cancelled: 1, overdue: 0},
    approved_internal: [{id: 'approved-1', task_id: 'source-1', title: '完善内部知识的来源核验方法', detail: 'PRIVATE_DETAIL_MUST_NOT_APPEAR', owner: 'research', owner_name: '研发 AI'}],
    blocked_internal: [{id: 'old-1', title: '旧版资料方案', owner: 'chief', owner_name: 'AI 幕僚长', block_reason: '来源任务内容在批准后已经更新'}],
    source_metrics_complete: false,
    employees: roles.map((role, index) => ({id: role.id, name: role.name, department: role.id, is_employee: false, active_tasks: index, delivered: index + 2, accepted: index, pending_lessons: 3, approved_lessons: 1, requires_review_lessons: 1, sourced_tasks: 2, total_tasks: 9}))
  }
};

const original = JSON.stringify(fixture);
const html = view.render(fixture);
assert.equal(JSON.stringify(fixture), original, 'Rendering must not mutate state');
assert.equal(html.includes('PRIVATE_DETAIL_MUST_NOT_APPEAR'), false, 'Approval details stay inside source task');
for (const status of statuses) assert.ok(html.includes(`op-card-${status}`), `Missing ${status} item`);
assert.equal((html.match(/data-op-review="accept"/g) || []).length, 1);
assert.equal((html.match(/data-op-review="rework"/g) || []).length, 3);
assert.equal((html.match(/data-assign=/g) || []).length, 3);
assert.ok(html.includes('拆解目标、组织协作并追踪交付。'));
assert.ok(html.includes('可复用经验'));
assert.ok(html.includes('经验待复核 1'));
assert.equal((html.match(/op-overdue/g) || []).length, 1);
assert.ok(html.includes('旧来源需核对'));
assert.ok(html.includes('“有来源记录的任务”数量可能不完整'));
assert.equal((html.match(/data-op-from-approval=/g) || []).length, 1, 'Stale approvals must have no create action');
assert.ok(view.render({}).includes('当前没有事项'));
assert.ok(view.employeeCards().includes('还未生成'));

const evil = '<img src=x onerror="window.INJECTED=1">';
const hostile = structuredClone(fixture);
for (const item of hostile.operations.items) {
  for (const key of ['id', 'task_id', 'title', 'owner', 'owner_name', 'deliverable', 'acceptance', 'review_note', 'result_hash']) item[key] = evil;
  item.status = 'awaiting_review';
  item.priority = evil;
}
hostile.operations.approved_internal[0].title = evil;
hostile.operations.approved_internal[0].id = evil;
hostile.roles[0].name = evil;
hostile.roles[0].job = evil;
hostile.operations.employees[0].name = evil;
hostile.operations.employees[0].id = evil;
assert.equal(view.render(hostile).includes('<img'), false, 'All dynamic text must be escaped');

(async () => {
  const output = path.join(__dirname, '_archive/operations-ui-20260920');
  fs.mkdirSync(output, {recursive: true});
  const browser = await chromium.launch({executablePath: browserPath, headless: true});
  const page = await browser.newPage({viewport: {width: 1500, height: 1100}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let requests = 0;
  await page.route('**/*', route => {requests += 1; return route.abort();});
  const css = fs.readFileSync(path.join(__dirname, 'dist/style.css'), 'utf8') + '\n' + fs.readFileSync(path.join(__dirname, 'dist/operations.css'), 'utf8');
  await page.setContent('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>执行中心合成数据验证</title><body><aside class="sidebar"><div class="brand">虚构公司 · UI 验证</div><p class="muted">合成数据，非实际经营记录</p></aside><main><section id="content"></section></main></body></html>');
  await page.addStyleTag({content: css});
  await page.addScriptTag({content: script});
  await page.evaluate(state => {document.querySelector('#content').innerHTML = window.OfficeOperations.render(state);}, fixture);
  assert.equal(await page.locator('.op-lane').count(), 4);
  assert.equal(await page.locator('.op-card').count(), 7);
  assert.equal(await page.locator('[data-op-review="accept"]').count(), 1);
  assert.equal(await page.locator('[data-op-review="accept"]').getAttribute('data-op-hash'), 'fixture-version-3');
  assert.equal(await page.locator('form#operation-create-form [required]').count(), 5);
  assert.equal(await page.locator('form#operation-create-form [name="due_at"]').getAttribute('type'), 'datetime-local');
  assert.equal(await page.locator('[name="instruction"]').getAttribute('maxlength'), '6500');
  assert.equal(await page.locator('[name="deliverable"]').getAttribute('maxlength'), '1200');
  assert.equal(await page.locator('[name="acceptance"]').getAttribute('maxlength'), '1200');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'Desktop has no horizontal overflow');
  await page.screenshot({path: path.join(output, '执行中心-桌面合成数据.png')});
  await page.locator('.op-compose>summary').click();
  await page.locator('[name="title"]').fill('内部验证样例');
  await page.locator('[name="instruction"]').fill('仅用于界面验证');
  await page.locator('[name="deliverable"]').fill('资料清单');
  await page.locator('[name="acceptance"]').fill('每条有来源');
  assert.equal(await page.locator('#operation-create-form').evaluate(form => form.checkValidity()), true);
  const values = await page.locator('#operation-create-form').evaluate(form => Object.fromEntries(new FormData(form)));
  assert.equal(values.owner, 'chief');
  assert.equal(values.priority, 'normal');
  assert.equal(values.title, '内部验证样例');
  await page.setViewportSize({width: 430, height: 932});
  await page.locator('.op-compose>summary').click();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'Mobile has no horizontal overflow');
  await page.screenshot({path: path.join(output, '执行中心-手机合成数据.png')});
  await page.evaluate(state => {document.querySelector('#content').innerHTML = window.OfficeOperations.render(state);}, hostile);
  assert.equal(await page.locator('#content img').count(), 0);
  assert.equal(await page.evaluate(() => window.INJECTED), undefined);
  assert.equal(requests, 0, 'Pure rendering must not make network requests');
  assert.deepEqual(errors, []);
  const result = {synthetic_data_only: true, desktop_and_mobile: true, no_horizontal_overflow: true, no_mutation: true, escaped_dynamic_text: true, form_contract: true, status_coverage: statuses, requests, errors};
  fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  await browser.close();
})().catch(error => {console.error(error); process.exitCode = 1;});

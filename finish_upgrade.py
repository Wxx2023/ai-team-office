from pathlib import Path
root=Path(__file__).parent
p=root/'dist/app.js';s=p.read_text('utf-8')
old='<div class="office-caption"><span>工位状态随真实任务更新'
new='${(state.organization?.active||officePreview)?`<div class="meeting-roster">${state.roles.map(r=>`<button class="button compact" data-office-role="${esc(r.id)}">${esc(r.name.replace(/（待批）/g,\'\'))}</button>`).join(\'\')}</div>`:\'\'}<div class="office-caption"><span>工位状态随真实任务更新'
assert old in s;s=s.replace(old,new,1)
p.write_text(s,'utf-8')
p=root/'dist/style.css';s=p.read_text('utf-8');s+='\n.meeting-roster{display:flex;flex-wrap:wrap;gap:8px;padding:14px 20px;border-top:1px solid #244353;background:#091724}.meeting-roster .button{color:#9fcbd6;border-color:#254b59}\n';p.write_text(s,'utf-8')
p=root/'使用说明.md';s=p.read_text('utf-8');a=s.index('#### 必须让 Ollama');b=s.index('\n## ',a)
s=s[:a]+'''#### 本地模型稳定性与验证（2026-09-20更新）

保留已有可用的 Ollama 服务，CPU 模式也允许运行，不再为启用显卡而强制终止其他程序的进程。仅在本地服务未运行时，尝试带 Intel 集成显卡参数启动本机已有模型。实际速度取决于机器负载。

本地生成采用流式读取：进度存入对应调用目录的 `local-progress.json`；收到取消时，在下一数据块检查处关闭生成连接。首响应/连续无数据超时为180秒，总生成上限15分钟。正文建议600汉字，输出最多3000 tokens。资料超过18000字符时保留前12000与后6000字符，并明确说明中段未覆盖。校验不通过或输出截断不视作成功。

9月20日两项本地真实推理：资料缺口分析37.3秒、约3254输入tokens的例会演练28.8秒；均通过应用结果结构校验。另一次模拟DeepSeek与Codex同时额度不足的切换演练，实际本地生成21.5秒成功。云端错误为隔离模拟，没有调用或消耗云端额度。上述测试不能保证所有复杂业务任务稳定完成。
'''+s[b:]
s+='''

## 2026-09-20：会议室、纪要版本与经验审阅

- 例会处于汇报、讨论、纪要整理阶段时，今日页自动显示会议桌，员工围桌并朝向桌心；会议结束后回工位。发言/暂停状态取自实际任务。新增专员也有席位，人员增加后重建角色场景。
- “预览会议室”仅切换画面，不创建会议、不调用模型；画面明确标注预览。点席位或下方员工按钮查看岗位。
- 会议报告补交或重做后，系统等待本轮子任务结束，存档原纪要，自动重新汇总。受每日调用上限和模型可用性约束。旧版本保存在 `data/deliverables/会议纪要历史/`，旧纪要的待审方案作废以免重复审批。已审批记录保留。
- AI团队的“员工交流与学习”显示经验筛查提示：同岗位近似重复、来源任务是否有效、价格或政策口径、项目事实、联系方式及适用范围。筛查只帮助排序，不自动确认、不删除原文。点击“整理经验审阅清单”可生成本地Markdown清单。
- 董事长确认的经验才供对应岗位与该部门新增专员参考；原始资料优先，经验不能代替最新政策、价格、收款凭证和检测报告。不同部门不共享人事经验。
'''
p.write_text(s,'utf-8');print('UI roster and documentation updated')

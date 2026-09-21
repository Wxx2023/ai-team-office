from pathlib import Path
root=Path(__file__).parent
p=root/'dist/3d/office3d.js';s=p.read_text('utf-8')
def edit(a,b):
 global s
 if a not in s:raise RuntimeError(a[:100])
 s=s.replace(a,b,1)
edit('  const clock = new THREE.Clock();','''  // Conference furniture belongs to the same scene, so scene changes keep animation alive.
  const conference = new THREE.Group();
  const table = new THREE.Mesh(new THREE.CylinderGeometry(2.65, 2.65, .16, 64), mat(0x173b4b,.4,.2));
  table.position.y=.81; table.scale.z=.72; table.receiveShadow=true; conference.add(table);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.65,.95,.72,32),mat(0x223342));
  base.position.y=.36; conference.add(base);
  const light = new THREE.Mesh(new THREE.TorusGeometry(2.55,.025,8,80),new THREE.MeshBasicMaterial({color:0x4fd6c8}));
  light.rotation.x=Math.PI/2;light.scale.y=.72;light.position.y=.9;conference.add(light);
  for(let i=0;i<9;i++){const a=i*Math.PI*2/9;const pad=new THREE.Mesh(new THREE.BoxGeometry(.35,.012,.25),mat(0x6dceca));pad.position.set(Math.sin(a)*2.18,.9,Math.cos(a)*1.54);pad.rotation.y=a;conference.add(pad);}
  conference.visible=false;scene.add(conference);
  let conferenceMode=false;
  function isMeeting(){return Boolean(state.organization?.active || state.scene_preview);}
  function applyRoom(){
    const next=isMeeting();
    if(next!==conferenceMode){camera.position.set(next?8:4.7,next?6:2.45,next?10:7);controls.target.set(0,1,0);}
    conferenceMode=next;conference.visible=next;
    Object.values(units).forEach((u,i)=>{
      if(u.walk)sitDown(u);
      u.workObjects.forEach(o=>o.visible=!next);
      const a=i*Math.PI*2/Math.max(state.roles.length,1);
      const x=Math.sin(a)*3.45,z=Math.cos(a)*2.7;
      u.targetPosition=next?new THREE.Vector3(x,0,z):u.officePosition;
      u.targetRotation=next?Math.atan2(-x,-z):0;
    });
    canvas.dataset.scene=next?'meeting':'office';
  }
  const clock = new THREE.Clock();''')
edit('    for (const r of state.roles) {\n      const u = units[r.id];', '    applyRoom();\n    for (const r of state.roles) {\n      const u = units[r.id];')
edit("u.label.querySelector('span').textContent = STATUS_TEXT[st.mode] || st.label;", "u.label.querySelector('span').textContent = conferenceMode ? (state.scene_preview?'会议室预览':(st.mode==='working'?'正在发言 / 整理':(['paused','offline'].includes(st.mode)?st.label:'参会 · 等待发言'))) : (STATUS_TEXT[st.mode] || st.label);")
edit('const [x, z] = LAYOUT[r.id] || [0, 0];',"const extra=state.roles.filter(x=>x.is_employee).findIndex(x=>x.id===r.id);\n      const [x, z] = LAYOUT[r.id] || [-5+(Math.max(extra,0)%2)*10,-4.5+Math.floor(Math.max(extra,0)/2)*1.2];")
edit('      const monitor = makeMonitor();', '      const workObjects=[desk];\n      const monitor = makeMonitor();\n      workObjects.push(monitor.group);')
edit('second.group.rotation.y = -0.1; g.add(second.group);','second.group.rotation.y = -0.1; g.add(second.group);workObjects.push(second.group);')
edit('        group: g, canvas:', '        workObjects,officePosition:g.position.clone(),targetPosition:g.position.clone(),targetRotation:0,\n        group: g, canvas:')
edit('    if (built) {\n      const chief', '    if (built && !conferenceMode) {\n      const chief')
edit('if (built && t > nextWalkAt)', 'if (built && !conferenceMode && t > nextWalkAt)')
edit('      const st = u.state ||', '''      u.group.position.lerp(u.targetPosition,Math.min(1,dt*3));
      const diff=Math.atan2(Math.sin(u.targetRotation-u.group.rotation.y),Math.cos(u.targetRotation-u.group.rotation.y));
      u.group.rotation.y+=diff*Math.min(1,dt*3);
      const st = u.state ||''')
edit('const w = busy ? 9 : (handoff ? 3.4 : 1.6);', 'const w = conferenceMode ? (busy ? 2.6 : .8) : (busy ? 9 : (handoff ? 3.4 : 1.6));')
p.write_text(s,'utf-8')
p=root/'dist/app.js';s=p.read_text('utf-8')
edit('let office3d = null;',"let office3d = null;\nlet officePreview=false,officeRosterKey='';")
edit('s.tasks, s.calls_today', 's.tasks, s.organization, s.roles, s.calls_today')
edit('九位AI员工，正在这里办公',"${state.organization?.active?'AI 团队会议室':(officePreview?'会议室预览 · 不召开会议':state.roles.length+'位 AI 员工的办公室')}")
edit('<span class="office-hint">拖动旋转', '<button class="button compact" data-action="preview-meeting">${officePreview?\'退出预览\':\'预览会议室\'}</button><span class="office-hint">拖动旋转')
edit('  if (office3d) {\n    //', "  const rosterKey=state.roles.map(x=>x.id).join(',');\n  if(office3d&&officeRosterKey!==rosterKey){office3d.dispose();office3d=null;}\n  officeRosterKey=rosterKey;\n  const sceneState={...state,scene_preview:officePreview};\n  if (office3d) {\n    //")
edit('office3d.update(state);', 'office3d.update(sceneState);')
edit('host, labels, state, selected:', 'host, labels, state:sceneState, selected:')
edit("'场景运行 ' + info.seconds", "(state.organization?.active?'例会场景 · ':officePreview?'会议室预览 · ':'场景运行 ') + info.seconds")
edit("case'new-task':", "case'preview-meeting':officePreview=!officePreview;return render();\n      case'lesson-review':b.disabled=true;await api('/api/lesson-review',{});await refresh();return toast('经验筛查清单已更新，原始经验状态未改变');\n      case'new-task':")
edit(" const ordered=[...lessons].sort", " const reviews=Object.fromEntries((data.review||[]).map(x=>[x.id,x]));\n const ordered=[...lessons].sort")
edit('<h3>经验库</h3>', '<h3>经验库 · 来源与适用范围筛查</h3><button class="button compact" data-action="lesson-review">整理经验审阅清单</button><p class="muted">筛查只提示重复、来源、政策与价格风险；确认后才进入对应岗位的后续任务。</p>')
edit('<p class="report">${esc(x.body)}</p><div class="inline-actions">', '<p class="report">${esc(x.body)}</p><div class="note-box">${esc(reviews[x.id]?.review_category||\'待筛查\')}：${esc((reviews[x.id]?.flags||[]).join(\'；\')||\'有来源与适用条件，可优先人工审阅\')}${reviews[x.id]?.duplicate_of?\'<br>近似经验：\'+esc(reviews[x.id].duplicate_of):\'\'}</div><div class="inline-actions">')
edit('${esc(x.day)} · ${esc(x.phase)}', '${esc(x.day)} · ${esc(x.phase)} · v${x.version||1}${x.minutes_stale?\' · 补交后待更新\':\'\'}')
edit('${r.name}</h2>', '${esc(r.name)}</h2>')
p.write_text(s,'utf-8')
print('Conference UI and lesson review integrated')

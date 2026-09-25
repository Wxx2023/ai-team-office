// Browser-local visual preferences only. No credentials or business records are stored.
export const SCENE_TEMPLATES = Object.freeze({
  'materials-tech': Object.freeze({label:'新材料研发', accent:'#089fba', palette:Object.freeze({floor:'#e5eef2', wall:'#f5f9fc', dark:'#17334c', secondary:'#e4aa43'})}),
  enterprise: Object.freeze({label:'现代企业', accent:'#416fa5', palette:Object.freeze({floor:'#e8e8e3', wall:'#faf9f5', dark:'#293b50', secondary:'#ba9360'})}),
  creative: Object.freeze({label:'创意协作', accent:'#9b61ca', palette:Object.freeze({floor:'#f0e9f0', wall:'#fff8f4', dark:'#45354f', secondary:'#ef9671'})})
});
const own = (o,k) => Object.prototype.hasOwnProperty.call(o,k);
const cleanText = (v,max=64) => typeof v==='string' ? Array.from(v.replace(/[\u0000-\u001f\u007f<>]/g,'').trim()).slice(0,max).join('') : '';
const object = v => v && typeof v==='object' && !Array.isArray(v) ? v : {};
export function normalizeSceneConfig(input={}) {
  const v=object(input), template=own(SCENE_TEMPLATES,v.template)?v.template:'materials-tech';
  return {template,companyName:cleanText(v.companyName)||'AI 团队办公室',companySecondaryName:cleanText(v.companySecondaryName),
    accent:typeof v.accent==='string' && /^#[0-9a-f]{6}$/i.test(v.accent)?v.accent.toLowerCase():SCENE_TEMPLATES[template].accent,
    quality:['auto','high','low'].includes(v.quality)?v.quality:'auto',
    enableLeisure:v.enableLeisure!==false,reducedMotion:v.reducedMotion===true,showDepartments:v.showDepartments!==false};
}
function key(state) {
  const c=object(state?.company);
  const id=cleanText(c.profile_id||c.id||c.company_id||c.company_name||'unregistered',160);
  return 'ai-office:scene:v1:'+encodeURIComponent(id);
}
function stored(state) {
  try { return object(JSON.parse(globalThis.localStorage?.getItem(key(state))||'{}')); }
  catch { return {}; }
}
function defaults(state) {
  let reducedMotion=false;
  try { reducedMotion=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true; } catch {}
  const sourceName=state?.company?.company_name||state?.company_name||'AI 团队办公室';
  const juny=sourceName==='乐清钧御新材料科技有限责任公司'||sourceName==='乐清钧御新材料科技有限公司';
  return {companyName:juny?'乐清钧御新材料科技有限公司':sourceName,companySecondaryName:juny?'賢御實業控股有限公司':'',reducedMotion};
}
export function resolveSceneConfig(state={}) {
  const config={...defaults(state),...stored(state)};
  if(state.company?.profile_id){config.companyName=state.company.company_name;config.companySecondaryName=state.company.company_secondary_name||'';}
  // Migrate the old wall wording while preserving unrelated enterprise/custom names.
  if(config.companyName==='乐清钧御新材料科技有限责任公司')config.companyName='乐清钧御新材料科技有限公司';
  return normalizeSceneConfig(config);
}
export function saveSceneConfig(state={},patch={}) {
  const p=object(patch), previous=resolveSceneConfig(state);
  if(own(p,'template') && p.template!==previous.template && !own(p,'accent')) previous.accent=SCENE_TEMPLATES[p.template]?.accent;
  const config=normalizeSceneConfig({...previous,...p});
  // A failed browser write must not be reported by the UI as a successful save.
  if(!globalThis.localStorage) throw new Error('当前浏览器无法保存场景偏好');
  globalThis.localStorage.setItem(key(state),JSON.stringify(config));
  return resolveSceneConfig(state);
}

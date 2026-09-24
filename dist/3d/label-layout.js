/* Screen-space label placement, independent of DOM and Three.js. */
export function layoutOfficeLabels(items, viewport, options = {}) {
  if (options.alwaysVisible) return layoutPersistentLabels(items, viewport, options);
  const padding = options.padding ?? 8, gap = options.gap ?? 5;
  const width = Number(viewport.width), height = Number(viewport.height);
  const maxVisible = options.maxVisible ?? Math.max(2, Math.min(12, Math.floor(width * height / 33000)));
  const occupied = [...(options.reservedRects || [])];
  const out = new Map();
  const ranked = [...items].sort((a, b) => {
    const score = item => (item.selected ? 1000 : 0) + (item.speaking ? 500 : 0) + (item.working ? 250 : 0) + (item.priority || 0);
    return score(b) - score(a) || String(a.id).localeCompare(String(b.id));
  });
  let shown = 0;
  for (const item of ranked) {
    const { id, x, y } = item;
    const w = Number(item.width), h = Number(item.height);
    const hidden = reason => out.set(id, { id, visible: false, reason });
    if (![width, height, x, y, w, h].every(Number.isFinite) || width <= 0 || height <= 0 || w <= 0 || h <= 0) {
      hidden('invalid'); continue;
    }
    if (item.eligible === false || (item.z !== undefined && (!Number.isFinite(item.z) || item.z <= -1 || item.z >= 1))
        || x < 0 || x > width || y < 0 || y > height) {
      hidden('out-of-view'); continue;
    }
    if (shown >= maxVisible) { hidden('capacity'); continue; }
    // Keep labels close to their person; if these local slots cannot fit, hide
    // the lower-priority label instead of sending it across the room.
    const dx = Math.min(w * .55 + gap, 86), dy = h + gap * 2;
    const candidates = [[0, 0], [0, -dy], [-dx, -dy * .5], [dx, -dy * .5],
                        [0, dy], [-dx, dy * .5], [dx, dy * .5]];
    if (item.selected && w <= width - padding * 2 && h <= height - padding * 2) {
      const edgeX = Math.max(padding + w / 2, Math.min(width - padding - w / 2, x));
      const edgeY = Math.max(padding + h, Math.min(height - padding, y));
      // A selected person near a corner should keep its full label visible.
      candidates.splice(1, 0, [edgeX - x, edgeY - y]);
    }
    let placed = false;
    for (const [offsetX, offsetY] of candidates) {
      const px = x + offsetX, py = y + offsetY;
      const rect = { l: px - w / 2, r: px + w / 2, t: py - h, b: py };
      if (rect.l < padding || rect.r > width - padding || rect.t < padding || rect.b > height - padding) continue;
      if (occupied.some(o => rect.l < o.r + gap && rect.r > o.l - gap && rect.t < o.b + gap && rect.b > o.t - gap)) continue;
      occupied.push(rect); shown++; placed = true;
      out.set(id, { id, visible: true, x: px, y: py, rect, displaced: Boolean(offsetX || offsetY) });
      break;
    }
    if (!placed) hidden('collision');
  }
  return items.map(item => out.get(item.id));
}

// Fixed-size screen labels: never cull a valid employee by distance, status or
// camera direction. The legacy capped layout remains available to other callers.
function layoutPersistentLabels(items, viewport, options) {
  const {width, height} = viewport, padding = 8, gap = 5;
  if (!(width > 0 && height > 0)) return items.map(i => ({id:i.id, visible:false, reason:'invalid-viewport'}));
  const obstacles = (options.reservedRects || []).filter(r => r.r > 0 && r.b > 0 && r.l < width && r.t < height);
  const occupied = [...obstacles], result = new Map();
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const intersects = (a,b) => a.l < b.r+gap && a.r > b.l-gap && a.t < b.b+gap && a.b > b.t-gap;
  const onScreen = i => !i.behind && Number.isFinite(i.x) && Number.isFinite(i.y) && i.z > -1 && i.z < 1 && i.x >= 0 && i.x <= width && i.y >= 0 && i.y <= height;
  const ranked = [...items].sort((a,b) => Number(onScreen(b))-Number(onScreen(a)) || String(a.id).localeCompare(String(b.id)));
  for (const item of ranked) {
    const w=item.width, h=item.height;
    const onscreen=onScreen(item);
    let x=Number.isFinite(item.x)?item.x:width/2, y=Number.isFinite(item.y)?item.y:height/2;
    // Behind-camera projections are mirrored by the caller to retain left/right.
    let direction = item.behind ? (x < width/2 ? '↶' : '↷') : '•';
    if (!onscreen && !item.behind) {
      direction=Math.abs((x-width/2)/width)>Math.abs((y-height/2)/height)?(x<width/2?'←':'→'):(y<height/2?'↑':'↓');
    }
    if (!onscreen) {
      if(direction==='←'||direction==='↶')x=padding+w/2;
      else if(direction==='→'||direction==='↷')x=width-padding-w/2;
      else if(direction==='↑')y=padding+h;
      else y=height-padding;
    }
    x=clamp(x,padding+w/2,width-padding-w/2);y=clamp(y,padding+h,height-padding);
    const candidates=[[x,y]];
    // Scan free slots across the screen, choosing the nearest to this head/edge.
    // Include obstacle edges so narrow usable strips do not disappear in a grid.
    const xs=new Set([padding+w/2,width-padding-w/2,x]);
    const ys=new Set([padding+h,height-padding,y]);
    for(let px=padding+w/2;px<=width-padding-w/2;px+=Math.max(36,w/2))xs.add(px);
    for(let py=padding+h;py<=height-padding;py+=h+gap)ys.add(py);
    for(const r of occupied){xs.add(r.r+gap+w/2);xs.add(r.l-gap-w/2);ys.add(r.b+gap+h);ys.add(r.t-gap);}
    for(const px of xs)for(const py of ys)candidates.push([px,py]);
    candidates.sort((a,b)=>(a[0]-x)**2+(a[1]-y)**2-((b[0]-x)**2+(b[1]-y)**2));
    let placement;
    for(const [px,py] of candidates){
      const rect={l:px-w/2,r:px+w/2,t:py-h,b:py};
      if(rect.l<padding||rect.r>width-padding||rect.t<padding||rect.b>height-padding||occupied.some(r=>intersects(rect,r)))continue;
      occupied.push(rect);
      placement={id:item.id,visible:true,x:px,y:py,rect,direction,offscreen:!onscreen,behind:!!item.behind,displaced:Math.hypot(px-item.x,py-item.y)>12};
      break;
    }
    // Finite screens cannot hold unlimited full names. Keep ALL employees in a
    // scrollable roster rather than dropping the lowest priority names.
    if(!placement){
      const xs=[padding,width-padding,...obstacles.flatMap(r=>[clamp(r.l-gap,padding,width-padding),clamp(r.r+gap,padding,width-padding)])];
      const ys=[padding,height-padding,...obstacles.flatMap(r=>[clamp(r.t-gap,padding,height-padding),clamp(r.b+gap,padding,height-padding)])];
      let area=0, roster={l:padding,t:height*.65,r:width-padding,b:height-padding};
      for(const l of xs)for(const r of xs)for(const t of ys)for(const b of ys){
        if(r-l<Math.min(200,width-2*padding)||b-t<50)continue;
        const box={l,r,t,b};
        if(obstacles.some(o=>box.l<o.r&&box.r>o.l&&box.t<o.b&&box.b>o.t))continue;
        if((r-l)*(b-t)>area){area=(r-l)*(b-t);roster=box;}
      }
      return items.map(i=>({id:i.id,visible:true,roster,direction:onScreen(i)?'•':i.behind?'↶':'↗',offscreen:!onScreen(i),behind:!!i.behind}));
    }
    result.set(item.id,placement);
  }
  return items.map(i=>result.get(i.id));
}

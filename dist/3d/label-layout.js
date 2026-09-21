/* Screen-space label placement, independent of DOM and Three.js. */
export function layoutOfficeLabels(items, viewport, options = {}) {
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

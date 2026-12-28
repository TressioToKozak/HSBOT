// Supported Computer Use transport. Pass an actual sky client and its latest
// observed WindowState. No fabricated handles, game process access or anti-cheat workarounds.
export async function executeOne(sky, observation, plan, bounds) {
  const window = observation?.window;
  const screenshotId = observation?.screenshots?.[0]?.id;
  if (!window || screenshotId == null) throw new Error('Fresh window screenshot required');
  if (!bounds || !(bounds.width > 0 && bounds.height > 0)) throw new Error('Observed bounds required');
  function point(p) {
    if (!p || !Number.isFinite(p.x) || !Number.isFinite(p.y) || p.x < 0 || p.y < 0 ||
        p.x >= bounds.width || p.y >= bounds.height) throw new Error('Point outside observed window');
    return p;
  }
  if (plan.kind === 'click') {
    const p = point(plan.point);
    await sky.click({window, screenshotId, x:p.x, y:p.y});
  } else if (plan.kind === 'drag') {
    const a = point(plan.from), b = point(plan.to);
    await sky.drag({window, screenshotId, from_x:a.x, from_y:a.y, to_x:b.x, to_y:b.y});
  } else if (plan.kind !== 'wait') throw new Error('Unsupported operation');
  // Any failure here means outcome unknown. Caller must observe, never resend.
  return await sky.get_window_state({window, include_screenshot:true, include_text:false});
}

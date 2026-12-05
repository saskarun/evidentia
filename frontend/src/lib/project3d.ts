// Pseudo-3D: rotate 3D points then perspective-project to 2D (Canvas 2D; no WebGL).
export interface P3 { x: number; y: number; z: number }
export interface Proj { sx: number; sy: number; scale: number; depth: number }

export function rotate(p: P3, yaw: number, pitch: number): P3 {
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
  const x1 = p.x * cy + p.z * sy, z1 = -p.x * sy + p.z * cy;
  return { x: x1, y: p.y * cp - z1 * sp, z: p.y * sp + z1 * cp };
}

export function project(p: P3, yaw: number, pitch: number, zoom: number, cx: number, cy: number, flat = false, fov = 700): Proj {
  if (flat) return { sx: cx + p.x * zoom, sy: cy + p.y * zoom, scale: 1, depth: 0 };
  const r = rotate(p, yaw, pitch);
  const scale = fov / (fov + r.z);
  return { sx: cx + r.x * scale * zoom, sy: cy + r.y * scale * zoom, scale, depth: r.z };
}

/** indices sorted far→near (painter's algorithm) */
export function depthOrder(projs: Proj[]): number[] {
  return projs.map((_, i) => i).sort((a, b) => projs[b].depth - projs[a].depth);
}

export function hitTest(projs: Proj[], radii: number[], x: number, y: number, zoom: number): number {
  let best = -1, bd = Infinity;
  for (let i = 0; i < projs.length; i++) {
    const r = Math.max(10, radii[i] * projs[i].scale * zoom) + 4, d = Math.hypot(projs[i].sx - x, projs[i].sy - y);
    if (d <= r && projs[i].depth < bd) { bd = projs[i].depth; best = i; }
  }
  return best;
}

// Tiny pub/sub so the Pipeline tab can highlight live stages emitted by the Chat tab.
type Fn = (e: any) => void;
const subs = new Set<Fn>();
export const bus = { emit: (e: any) => subs.forEach((f) => f(e)), on: (f: Fn) => { subs.add(f); return () => { subs.delete(f); }; } };

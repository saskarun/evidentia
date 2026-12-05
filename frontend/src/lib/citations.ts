// Turns "[Source: DOC | REF]" markers into markdown links with a custom scheme, so the markdown renderer
// can show tappable chips. Also supports multiple refs in one marker: [Source: DOC | E1, E2].
export interface Cite { doc: string; ref: string }

const RE = /\[Source:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]/g;

export function citationsToLinks(md: string): string {
  // Consecutive refs to the same document get numbered labels (HA-FORMULARY, HA-FORMULARY ·2) so chips stay distinguishable.
  let prevDoc = "", prevEnd = -1, n = 0;
  return md.replace(RE, (m: string, doc: string, refs: string, offset: number) => {
    const d = doc.trim(), adjacent = prevEnd >= 0 && /^\s*$/.test(md.slice(prevEnd, offset));
    if (!(adjacent && d === prevDoc)) n = 0;
    prevDoc = d; prevEnd = offset + m.length;
    return refs.split(/[,;]\s*/).filter(Boolean).map((r) => { n++; return `[${d}${n > 1 ? ` ·${n}` : ""}](cite:${encodeURIComponent(d)}/${encodeURIComponent(r.trim())})`; }).join(" ");
  });
}

export function parseCiteHref(href: string): Cite | null {
  if (!href.startsWith("cite:")) return null;
  const [doc, ref] = href.slice(5).split("/");
  if (!doc || !ref) return null;
  return { doc: decodeURIComponent(doc), ref: decodeURIComponent(ref) };
}

export function extractCitations(md: string): Cite[] {
  const out: Cite[] = [];
  for (const m of md.matchAll(RE)) for (const r of m[2].split(/[,;]\s*/)) if (r) out.push({ doc: m[1].trim(), ref: r.trim() });
  return out;
}

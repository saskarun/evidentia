export interface SseEvent { event: string; data: any }

/** Incremental SSE parser: feed text chunks, get complete events. */
export class SseParser {
  private buf = "";
  push(chunk: string): SseEvent[] {
    this.buf += chunk.replace(/\r\n/g, "\n");
    const out: SseEvent[] = [];
    let i: number;
    while ((i = this.buf.indexOf("\n\n")) >= 0) {
      const block = this.buf.slice(0, i); this.buf = this.buf.slice(i + 2);
      let event = "message", data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) { try { out.push({ event, data: JSON.parse(data) }); } catch { /* ignore malformed */ } }
    }
    return out;
  }
}

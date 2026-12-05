import { memo } from "react";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import { citationsToLinks, parseCiteHref, Cite } from "../lib/citations";
import { FileText } from "lucide-react";

// Allow our own "cite:" scheme through sanitization; everything else keeps the default (safe) schema.
const schema = { ...defaultSchema, protocols: { ...defaultSchema.protocols, href: [...(defaultSchema.protocols?.href ?? []), "cite"] } };

export const Markdown = memo(function Markdown({ text, onCite }: { text: string; onCite?: (c: Cite) => void }) {
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]} rehypePlugins={[[rehypeSanitize, schema]]}
        urlTransform={(u) => (u.startsWith("cite:") ? u : defaultUrlTransform(u))}
        components={{
          a: ({ href, children }) => {
            const c = href ? parseCiteHref(href) : null;
            if (c) return <a className="chip" role="button" tabIndex={0} href="#" title={`${c.doc} · ${c.ref}`} onClick={(e) => { e.preventDefault(); onCite?.(c); }}
              onKeyDown={(e) => { if (e.key === "Enter") onCite?.(c); }}><FileText size={11} />{children}</a>;
            return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
          },
        }}
      >{citationsToLinks(text)}</ReactMarkdown>
    </div>
  );
});

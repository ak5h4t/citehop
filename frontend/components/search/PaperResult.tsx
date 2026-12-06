import Link from "next/link";

import { Chip, buttonSecondary } from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import { paperHref } from "@/lib/library";
import { VIA_HINT, VIA_LABEL, VIA_TONE } from "@/lib/search";

const small = `${buttonSecondary} !px-3 !py-1.5 !text-[13px]`;

/** One ranked paper: how it was found, the citation link that brought it in, and actions. */
export function PaperResult({
  hit,
  label,
  titles,
  graphHref,
  onInspect,
}: {
  hit: Schemas["PaperHit"];
  label?: string;
  titles: Map<number, string>; // corpusid -> title of the other hits, for the citation path
  graphHref: string;
  onInspect: () => void;
}) {
  return (
    <li id={`paper-${hit.corpusid}`} className="rounded-[var(--radius-card)] border border-line bg-card p-4 transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-px hover:border-line-strong hover:shadow-[0_14px_40px_-18px_#8b7cff66] sm:p-5">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="grid size-7 place-items-center rounded-full border border-line-strong font-mono text-ink" aria-label={`Rank ${hit.rank}`}>
          {hit.rank}
        </span>
        <span className="sr-only">Found via:</span>
        {hit.found_via.map((via) => <span key={via} title={VIA_HINT[via]}><Chip tone={VIA_TONE[via]}>{VIA_LABEL[via]}</Chip></span>)}
        <span className="font-mono text-muted" title="Configuration-specific score; not comparable across configurations or a probability">
          score {hit.score.toFixed(3)}
        </span>
        {label && <Chip tone="accent">Cited as {label}</Chip>}
      </div>
      <h3 className="mt-3 text-lg font-medium leading-snug tracking-[-0.01em] [overflow-wrap:anywhere]">
        <Link href={paperHref(hit.corpusid)} className="hover:text-accent-soft">{hit.title || "(untitled)"}</Link>
      </h3>
      <p className="mt-1 font-mono text-xs text-muted">{hit.year ?? "no year"} · cited by {hit.n_cited_by} in the corpus</p>
      {(hit.path ?? []).length > 0 && (
        <p className="mt-2 rounded-[var(--radius-control)] border border-accent/30 bg-accent-tint px-3 py-2 text-[13px] text-accent-soft [overflow-wrap:anywhere]">
          <span className="font-medium">Citation path: </span>
          {(hit.path ?? []).map((step, i) => (
            <span key={`${step.source}-${step.target}`}>
              {i === 0 && <PaperName id={step.source} titles={titles} />}
              {" "}{step.rel === "cites" ? "cites" : "is cited by"}{" "}
              <PaperName id={step.target} titles={titles} self={step.target === hit.corpusid} />
            </span>
          ))}
        </p>
      )}
      {hit.abstract && <p className="mt-2 line-clamp-4 whitespace-pre-line text-[15px] text-muted [overflow-wrap:anywhere]">{hit.abstract}</p>}
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={onInspect} className={small}>Inspect abstract</button>
        <Link href={graphHref} className={small}>Explore connections</Link>
        <a href={hit.source_url} target="_blank" rel="noopener noreferrer" className={small}>
          Semantic Scholar<span aria-hidden>↗</span><span className="sr-only">(opens in a new tab)</span>
        </a>
      </div>
    </li>
  );
}

function PaperName({ id, titles, self = false }: { id: number; titles: Map<number, string>; self?: boolean }) {
  if (self) return <span>this paper</span>;
  const title = titles.get(id);
  return title ? <a href={`#paper-${id}`} className="underline decoration-accent/50 underline-offset-2 hover:text-ink">{title}</a> : <Link href={paperHref(id)} className="underline decoration-amber/40 underline-offset-2 hover:text-ink">paper {id}</Link>;
}

/** The tags on this page's cards, each with its colour and what it means. */
export function ViaLegend({ vias }: { vias: Schemas["PaperHit"]["found_via"] }) {
  const order: Schemas["PaperHit"]["found_via"] = ["kw", "vec", "cite", "concept", "author"];
  const shown = order.filter((via) => vias.includes(via));
  if (shown.length === 0) return null;
  return (
    <details className="group text-xs text-muted">
      <summary className="list-none rounded-[var(--radius-control)] px-2 py-1 hover:text-ink [&::-webkit-details-marker]:hidden">
        What do the tags mean? <span aria-hidden className="inline-block transition-transform group-open:rotate-90">›</span>
      </summary>
      <ul className="mt-2 grid gap-2 rounded-[var(--radius-control)] border border-line bg-strip p-3 sm:grid-cols-2">
        {shown.map((via) => (
          <li key={via} className="flex items-start gap-2">
            <Chip tone={VIA_TONE[via]}>{VIA_LABEL[via]}</Chip>
            <span className="leading-5">{VIA_HINT[via]}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

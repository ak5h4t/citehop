// Search state lives in the URL, so reloads, back/forward, and returning from Graph restore the
// same query and configuration. Only retrieval re-runs from the URL; generation never does.
import type { Schemas } from "@/lib/api/client";
import type { SearchParams } from "@/lib/library";

export type Config = Schemas["PaperSearchRequest"]["config"];
export type SearchState = { q: string; config: Config };

export const DEFAULT_CONFIG: Config = "N";
/** Configurations offered on the Search page (all configs stay available in the API). */
export const CONFIG_CHOICES: { config: Config; label: string; hint: string }[] = [
  { config: "M", label: "Keyword", hint: "BM25 over title and abstract, scored in SQL." },
  { config: "B", label: "Meaning", hint: "Cosine similarity of BGE vectors, through the HNSW index." },
  { config: "N", label: "Fused", hint: "BM25 and meaning merged with reciprocal rank fusion, in SQL. Fast, and the default." },
  { config: "R", label: "Reranked", hint: "Fused, then a cross-encoder rereads the top 30 against your question. Best ranking, slower." },
  { config: "E", label: "CiteHop", hint: "Fused seeds, then one citation hop both ways, weighted by seed similarity." },
  { config: "H", label: "Cited together", hint: "CiteHop plus papers cited next to a seed by a third paper." },
  { config: "K", label: "Concepts", hint: "CiteHop plus papers that share a rare method, task, dataset or metric with a seed." },
];
const CONFIGS = new Set<string>(["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "R", "P"]);
export const RESULT_COUNT = 10;
export const ANSWER_SOURCES = 5; // the answer route accepts at most five papers
const MAX_QUERY = 1000;

type Via = Schemas["PaperHit"]["found_via"][number];

export const VIA_LABEL: Record<Via, string> = {
  kw: "Keyword", vec: "Meaning", cite: "Citation", concept: "Concept", author: "Author",
};
/** One colour per way a paper was found: iris for the graph, teal for meaning and people, amber for concepts. */
export const VIA_TONE: Record<Via, "neutral" | "teal" | "accent" | "category"> = {
  kw: "neutral", vec: "teal", cite: "accent", concept: "category", author: "teal",
};
/** What each tag means, for the legend and tooltips. */
export const VIA_HINT: Record<Via, string> = {
  kw: "Matched the words of your question (MariaDB full-text).",
  vec: "Close in meaning to your question (BGE vectors).",
  cite: "Cites or is cited by a top match.",
  concept: "Shares a rare method, task, dataset or metric with a top match.",
  author: "Written by an author of a top match.",
};

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export function parseSearchState(params: SearchParams): SearchState {
  const config = first(params.config)?.toUpperCase();
  return {
    q: (first(params.q) ?? "").trim().slice(0, MAX_QUERY),
    config: config && CONFIGS.has(config) ? (config as Config) : DEFAULT_CONFIG,
  };
}

/** Query string for a search; the default configuration is omitted. */
export function searchQuery(state: SearchState): string {
  const query = new URLSearchParams();
  if (state.q) query.set("q", state.q);
  if (state.config !== DEFAULT_CONFIG) query.set("config", state.config);
  return query.toString();
}

export function searchHref(state: SearchState): string {
  const query = searchQuery(state);
  return query ? `/?${query}` : "/";
}

/** Stable identity of a committed search; any change invalidates its answer. */
export function searchKey(state: SearchState): string {
  return searchQuery(state);
}

/**
 * Graph deep link: the seed paper, the search to return to (whitelisted keys only, re-parsed on
 * arrival), and the hit corpusids for badges. Never credentials.
 */
export function graphHrefFromSearch(corpusid: number, state: SearchState, hitIds: number[]): string {
  const query = new URLSearchParams({ node: `paper:${corpusid}` });
  const back = searchQuery(state);
  if (back) query.set("search", back);
  const sources = [...new Set(hitIds)].slice(0, RESULT_COUNT);
  if (sources.length) query.set("sources", sources.join(","));
  return `/graph?${query}`;
}

export type GraphSearchContext = { search: SearchState; sources: number[] };

export function parseGraphSearchContext(params: SearchParams): GraphSearchContext | null {
  const raw = first(params.search);
  if (!raw) return null;
  const search = parseSearchState(Object.fromEntries(new URLSearchParams(raw)));
  if (!search.q) return null;
  const sources = (first(params.sources) ?? "")
    .split(",")
    .filter((id) => /^[1-9][0-9]{0,15}$/.test(id))
    .map(Number)
    .slice(0, RESULT_COUNT);
  return { search, sources };
}

/** Splits answer text into plain strings and citation labels, mirroring citehop.rag.BRACKET. */
export type AnswerPart = { text: string } | { labels: string[]; raw: string };

export function splitCitations(text: string, known: Set<string>): AnswerPart[] {
  const parts: AnswerPart[] = [];
  const bracket = /\[([^[\]\n]{1,40})\]/g;
  let last = 0;
  for (const match of text.matchAll(bracket)) {
    const labels = match[1].split(/[,;]/).map((t) => t.trim().toUpperCase()).filter((t) => known.has(t));
    if (!labels.length) continue;
    if (match.index > last) parts.push({ text: text.slice(last, match.index) });
    parts.push({ labels, raw: match[0] });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}

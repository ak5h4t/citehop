// Library list state lives in the URL, so reloads, back/forward, and returning from a paper
// detail page all restore the same filter and page.
export const PAGE_SIZE = 20;
const MAX_TITLE = 200; // citehop.library.MAX_TITLE_FILTER_CHARS
const MAX_PAGE = 10_000;
export const MAX_CORPUS_ID = Number.MAX_SAFE_INTEGER;

export type SearchParams = Record<string, string | string[] | undefined>;
export type ListState = { title?: string; page: number };

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function text(value: string | string[] | undefined, max: number): string | undefined {
  const trimmed = first(value)?.trim();
  return trimmed ? trimmed.slice(0, max) : undefined;
}

export function pageNumber(value: string | string[] | undefined): number {
  const n = Number(first(value));
  return Number.isInteger(n) && n >= 1 ? Math.min(n, MAX_PAGE) : 1;
}

export function parseListState(params: SearchParams): ListState {
  return { title: text(params.title, MAX_TITLE), page: pageNumber(params.page) };
}

/** Query string for a list state; page 1 and an empty filter are omitted. */
export function listQuery(state: ListState): string {
  const query = new URLSearchParams();
  if (state.title) query.set("title", state.title);
  if (state.page > 1) query.set("page", String(state.page));
  return query.toString();
}

export function libraryHref(state: ListState): string {
  const query = listQuery(state);
  return query ? `/library?${query}` : "/library";
}

/** Detail links carry the list state in `back`, so "Back to Library" restores it exactly. */
export function paperHref(corpusid: number, state?: ListState): string {
  const back = state ? listQuery(state) : "";
  return back ? `/library/${corpusid}?${new URLSearchParams({ back })}` : `/library/${corpusid}`;
}

/** Only known list keys are read back, so `back` cannot redirect elsewhere. */
export function parseBack(value: string | string[] | undefined): ListState {
  return parseListState(Object.fromEntries(new URLSearchParams(first(value) ?? "")));
}

/** A corpusid from a URL segment, or null. */
export function corpusId(raw: string | undefined): number | null {
  if (!raw || !/^[1-9][0-9]{0,15}$/.test(raw)) return null;
  const n = Number(raw);
  return n <= MAX_CORPUS_ID ? n : null;
}

export function graphHref(corpusid: number): string {
  return `/graph?node=paper:${corpusid}`;
}

export function pageCount(total: number, pageSize: number): number {
  return Math.max(1, Math.ceil(total / pageSize));
}

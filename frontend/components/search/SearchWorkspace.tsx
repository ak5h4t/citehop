"use client";

import { Icon } from "@/components/icons";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useTransition, type FormEvent } from "react";

import { Chip, EmptyState, ErrorState, Skeleton, buttonPrimary, buttonSecondary, inputClass } from "@/components/ui";
import { api, isApiError, type Schemas } from "@/lib/api/client";
import type { Example } from "@/lib/examples";
import {
  ANSWER_SOURCES, CONFIG_CHOICES, RESULT_COUNT, graphHrefFromSearch, searchHref, searchKey,
  type Config, type SearchState,
} from "@/lib/search";

import { AnswerCard, type AnswerState } from "./AnswerCard";
import { answerFailure, searchFailure, type Failure, type Recovery } from "./errors";
import { PaperResult, ViaLegend } from "./PaperResult";
import { PassageInspector, type Inspected } from "./PassageInspector";

type SearchResult =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ok"; data: Schemas["PaperSearchResponse"] }
  | { kind: "failed"; failure: Failure };

// Answers survive navigation (e.g. Search → Graph → back) without a second generation call. The
// key pins the search and the exact papers, so a cached answer is only reused for the same evidence.
const cacheKey = (key: string, ids: number[]) => `citehop:paper-answer:${JSON.stringify([key, ids])}`;

function readCachedAnswer(id: string): Schemas["AnswerResponse"] | null {
  try {
    const raw = sessionStorage.getItem(id);
    return raw ? (JSON.parse(raw) as Schemas["AnswerResponse"]) : null;
  } catch {
    return null;
  }
}

const otherConfig = (config: Config): Config => (config === "M" ? "B" : "M");
const configLabel = (config: Config) => CONFIG_CHOICES.find((c) => c.config === config)?.label ?? `Config ${config}`;

export function SearchWorkspace({ initial, examples }: { initial: SearchState; examples: Example[] | null }) {
  // The parent keys this component by the committed search, so it is fixed for this instance.
  const [committed] = useState(initial);
  const router = useRouter();
  const [navigating, startTransition] = useTransition();
  const committedKey = searchKey(committed);
  const [query, setQuery] = useState(committed.q);
  const [config, setConfig] = useState<Config>(committed.config);
  const [formError, setFormError] = useState<string | null>(null);
  const [result, setResult] = useState<SearchResult>(committed.q ? { kind: "loading" } : { kind: "idle" });
  const [attempt, setAttempt] = useState(0);
  const [answer, setAnswer] = useState<AnswerState>({ kind: "idle" });
  const [inspected, setInspected] = useState<Inspected | null>(null);
  // Bumped whenever the current answer becomes invalid; responses carrying an older token are dropped.
  const answerToken = useRef(0);
  const generating = useRef(false);

  const dirty = searchKey({ q: query.trim(), config }) !== committedKey;

  // Retrieval only. The component is keyed by the committed search, so a new search remounts it;
  // aborting on cleanup means an older response can never replace a newer one.
  // "/" jumps to the search box from anywhere on the page, as on most search sites.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))) return;
      event.preventDefault();
      document.getElementById("q")?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!committed.q) return;
    const controller = new AbortController();
    (async () => {
      try {
        const { data, error, response } = await api.POST("/api/v1/papers/search", {
          body: { query: committed.q, config: committed.config, k: RESULT_COUNT },
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (!data) return setResult({ kind: "failed", failure: searchFailure(response.status, isApiError(error) ? error : null) });
        setResult({ kind: "ok", data });
        const cached = readCachedAnswer(cacheKey(committedKey, data.hits.slice(0, ANSWER_SOURCES).map((h) => h.corpusid)));
        if (cached) setAnswer({ kind: "done", data: cached });
      } catch {
        if (!controller.signal.aborted) setResult({ kind: "failed", failure: searchFailure(null, null) });
      }
    })();
    return () => controller.abort();
  }, [committed, committedKey, attempt]);

  const invalidateAnswer = useCallback(() => {
    answerToken.current += 1;
    generating.current = false;
    setAnswer((a) => (a.kind === "idle" ? a : { kind: "idle" }));
    setInspected(null);
  }, []);

  function go(next: SearchState) {
    invalidateAnswer();
    if (searchKey(next) === committedKey) {
      // Same search again (retry): reuse this instance; the effect re-runs on `attempt`.
      setResult({ kind: "loading" });
      setAttempt((n) => n + 1);
    } else startTransition(() => router.push(searchHref(next), { scroll: false }));
  }

  function submit(event?: FormEvent, override?: Partial<SearchState>) {
    event?.preventDefault();
    const q = (override?.q ?? query).trim();
    if (!q) return setFormError("Type a question to search.");
    setFormError(null);
    go({ q, config: override?.config ?? config });
  }

  function chooseConfig(next: Config) {
    setConfig(next);
    invalidateAnswer();
    if (query.trim()) submit(undefined, { config: next });
  }

  function recover(action: Recovery) {
    if (action === "keyword") {
      setConfig("M");
      go({ ...committed, config: "M" });
    } else go(committed);
  }

  const hits = result.kind === "ok" ? result.data.hits : [];
  const answerData = answer.kind === "done" ? answer.data : null;

  async function generate() {
    if (result.kind !== "ok" || !hits.length || dirty || generating.current) return;
    generating.current = true;
    const token = ++answerToken.current;
    const ids = hits.slice(0, ANSWER_SOURCES).map((h) => h.corpusid);
    setAnswer({ kind: "pending" });
    let next: AnswerState;
    try {
      const { data, error, response } = await api.POST("/api/v1/papers/answer", { body: { question: committed.q, corpusids: ids } });
      next = data ? { kind: "done", data } : { kind: "failed", failure: answerFailure(response.status, isApiError(error) ? error : null) };
      if (data && (data.status === "answered" || data.status === "insufficient_evidence")) {
        try {
          sessionStorage.setItem(cacheKey(committedKey, ids), JSON.stringify(data));
        } catch {
          // Storage full or disabled: the answer still shows, it just is not restored later.
        }
      }
    } catch {
      next = { kind: "failed", failure: answerFailure(null, null) };
    }
    // The provider call is not cancelled by edits; its late result is simply not shown.
    if (token !== answerToken.current) return;
    generating.current = false;
    setAnswer(next);
  }

  const citedLabel = new Map(Object.entries(answerData?.citation_map ?? {}).map(([label, chunkId]) => [chunkId, label]));
  const graphHref = (corpusid: number) => graphHrefFromSearch(corpusid, committed, hits.map((h) => h.corpusid));
  const titles = new Map(hits.map((h) => [h.corpusid, h.title || "(untitled)"]));
  function inspectCitation(label: string) {
    const source = answerData?.sources.find((s) => s.label === label);
    if (!source) return;
    setInspected({ chunkId: source.chunk_id, articleId: source.article_id, title: source.title, sourceUrl: source.source_url, passage: source.passage, rank: source.rank, label });
  }
  const busy = navigating || result.kind === "loading";
  const hint = CONFIG_CHOICES.find((c) => c.config === config)?.hint ?? "One of the graded configurations A to N, R or P.";

  return (
    <>
      <form onSubmit={submit} role="search" aria-label="Search the papers" className="search-composer">
        <label htmlFor="q" className="mb-4 flex items-center gap-2 text-sm font-medium"><Icon name="spark" className="text-accent" width="17" height="17" /> Which papers are you looking for?<span className="ml-auto hidden text-xs font-normal text-muted sm:inline">Press <kbd className="rounded border border-line-strong bg-page px-1.5 py-0.5 font-mono text-[11px] text-ink">/</kbd> to search</span></label>
        <div className="flex flex-col gap-3 lg:flex-row">
          <input
            id="q"
            name="q"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              invalidateAnswer();
            }}
            maxLength={1000}
            autoComplete="off"
            placeholder="Describe the paper you need, e.g. a dataset for multi-hop question answering"
            className={`${inputClass} !bg-page/60 !py-4 !text-base`}
          />
          <button type="submit" disabled={busy} className={`${buttonPrimary} shrink-0 whitespace-nowrap !px-6 !py-3 !text-base`}>
            {busy ? "Searching..." : "Find papers"}<Icon name="arrow" width="18" height="18" />
          </button>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-3">
          <fieldset className="flex flex-wrap items-center gap-2">
            <legend className="sr-only">Search configuration</legend>
            <span aria-hidden className="text-sm text-muted">Search with</span>
            <div className="inline-flex flex-wrap rounded-[var(--radius-control)] border border-line bg-page p-1">
              {CONFIG_CHOICES.map((c) => (
                <label key={c.config} className="cursor-pointer">
                  <input type="radio" name="config" value={c.config} checked={config === c.config} onChange={() => chooseConfig(c.config)} className="peer sr-only" />
                  <span className="block rounded-[7px] px-3 py-1.5 text-sm text-muted peer-checked:bg-accent-tint peer-checked:font-medium peer-checked:text-accent-soft peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-accent-soft">
                    {c.label} <span className="font-mono text-[11px] opacity-70">{c.config}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <p className="text-sm text-muted">{hint}</p>
        </div>
        {formError && <p role="alert" className="mt-3 text-sm text-danger">{formError}</p>}
      </form>

      {!committed.q && examples && examples.length > 0 && (
        <details open className="mt-6">
          <summary className="cursor-pointer text-sm text-muted hover:text-ink">A spark for your next question <span className="ml-2 text-[10px] uppercase tracking-wider opacity-70">LitSearch dev questions</span></summary>
          <ul className="mt-4 grid gap-3 xl:grid-cols-3">
            {examples.map((ex, index) => (
              <li key={ex.id}>
                <button type="button" onClick={() => { setQuery(ex.question); go({ q: ex.question, config }); }} className="sample-card group">
                  <span className="mb-1 flex w-full items-center justify-between font-mono text-[10px] text-muted"><span>QUESTION {String(index + 1).padStart(2, "0")}</span><Icon name="arrow" width="16" height="16" className="text-accent transition-transform group-hover:translate-x-1" /></span>
                  <span className="flex-1 [overflow-wrap:anywhere]">{ex.question}</span>
                  <span className="flex flex-wrap gap-1.5"><Chip tone="neutral">{ex.kind === "specific" ? "Specific" : "Broad"}</Chip></span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-4 max-w-xl text-[11px] leading-5 text-muted">Samples retrieve papers only. They come from the dev split; test questions are never shown.</p>
        </details>
      )}

      <div className="mt-8" aria-live="polite" aria-busy={busy}>
        {result.kind === "loading" && <ResultsSkeleton />}
        {result.kind === "failed" && (
          <ErrorState
            title={result.failure.title}
            action={result.failure.recovery.map((r) => (
              <button key={r} type="button" onClick={() => recover(r)} className={buttonSecondary}>
                {{ retry: "Try again", keyword: "Search by keyword instead", "search-again": "Search again", wait: "Try again" }[r]}
              </button>
            ))}
          >
            <p>{result.failure.message}</p>
          </ErrorState>
        )}
        {result.kind === "ok" && hits.length === 0 && (
          <EmptyState
            icon="∅"
            title="No papers matched"
            action={<button type="button" onClick={() => { setConfig(otherConfig(committed.config)); go({ ...committed, config: otherConfig(committed.config) }); }} className={buttonSecondary}>Try {configLabel(otherConfig(committed.config))} search</button>}
          >
            <p>{committed.config === "A" || committed.config === "M" ? "No title or abstract contains these words." : "No paper came back for this question."} There is nothing to answer from.</p>
          </EmptyState>
        )}
        {result.kind === "ok" && hits.length > 0 && (
          <div className="flex flex-col gap-6">
            {dirty && (
              <p role="status" className="rounded-xl border border-amber/30 bg-amber-tint px-4 py-3 text-sm text-amber">
                Showing papers for “{committed.q}”. Your edits are not searched yet: choose Find papers to update them.
              </p>
            )}
            <AnswerCard
              state={answer}
              sourceCount={Math.min(hits.length, ANSWER_SOURCES)}
              blockedReason={dirty ? "Find papers for your edited search before generating." : null}
              onGenerate={generate}
              onCite={inspectCitation}
              onSearchAgain={() => recover("search-again")}
            />
            <section aria-labelledby="sources-title">
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="sources-title" className="text-[17px] font-medium">
                  {hits.length} ranked {hits.length === 1 ? "paper" : "papers"}
                  <span className="ml-2 text-sm font-normal text-muted">config {result.data.config}: {result.data.about}</span>
                </h2>
                <ViaLegend vias={[...new Set(hits.flatMap((h) => h.found_via))]} />
              </div>
              <ol className="flex flex-col gap-3">
                {hits.map((hit) => (
                  <PaperResult
                    key={hit.corpusid}
                    hit={hit}
                    label={citedLabel.get(`paper:${hit.corpusid}`)}
                    titles={titles}
                    graphHref={graphHref(hit.corpusid)}
                    onInspect={() => setInspected({ chunkId: `paper:${hit.corpusid}`, articleId: hit.corpusid, title: hit.title || "(untitled)", sourceUrl: hit.source_url, passage: hit.abstract ?? hit.title, rank: hit.rank })}
                  />
                ))}
              </ol>
            </section>
            <details className="text-sm text-muted">
              <summary className="cursor-pointer hover:text-ink">Search details</summary>
              <dl className="mt-2 grid gap-x-6 gap-y-1 font-mono text-xs sm:grid-cols-[auto_1fr]">
                <dt>Configuration</dt><dd>{result.data.config}: {result.data.about}</dd>
                <dt>Query embedding</dt><dd>{result.data.timings.embedding_ms === null ? "not used" : `${result.data.timings.embedding_ms.toFixed(1)} ms`}</dd>
                <dt>Retrieval (SQL)</dt><dd>{result.data.timings.retrieval_ms.toFixed(1)} ms</dd>
                <dt>Total (server)</dt><dd>{result.data.timings.total_ms.toFixed(1)} ms</dd>
              </dl>
            </details>
          </div>
        )}
      </div>
      <PassageInspector item={inspected} graphHref={graphHref} onClose={() => setInspected(null)} />
    </>
  );
}

function ResultsSkeleton() {
  return (
    <div className="flex flex-col gap-3" aria-label="Loading papers">
      {[0, 1, 2].map((i) => (
        <div key={i} className="rounded-[var(--radius-card)] border border-line bg-card p-5">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="mt-3 h-5 w-2/3" />
          <Skeleton className="mt-3 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-5/6" />
        </div>
      ))}
    </div>
  );
}

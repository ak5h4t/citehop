"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { buttonPrimary, buttonSecondary, inputClass } from "@/components/ui";
import { libraryHref, type ListState } from "@/lib/library";

export function FilterBar({ state }: { state: ListState }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  function apply(form: FormData) {
    const title = String(form.get("title") ?? "").trim() || undefined;
    startTransition(() => router.push(libraryHref({ title, page: 1 })));
  }

  return (
    <form
      // Remount on URL changes so the input shows the active filter after back/forward.
      key={state.title ?? ""}
      action={apply}
      role="search"
      aria-label="Filter papers"
      className="grid gap-4 rounded-[var(--radius-card)] border border-line bg-panel p-4 sm:p-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end"
    >
      <label className="flex flex-col gap-1.5 text-sm text-muted">
        Title contains
        <input name="title" defaultValue={state.title} maxLength={200} placeholder="e.g. translation" className={inputClass} />
      </label>
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={pending} className={buttonPrimary}>
          {pending ? "Filtering..." : "Apply filter"}
        </button>
        {state.title && (
          <button type="button" disabled={pending} onClick={() => startTransition(() => router.push(libraryHref({ page: 1 })))} className={buttonSecondary}>
            Clear
          </button>
        )}
      </div>
    </form>
  );
}

// User-facing explanations for knowledge-graph request failures (docs/API.md error table).
// `blocksTraversal` disables Expand / Path until the user retries.
import type { ApiError } from "@/lib/api/client";

export type GraphProblem = {
  kind: "unavailable" | "not_found" | "invalid" | "unreachable" | "other";
  title: string;
  message: string;
  blocksTraversal: boolean;
};

export function graphProblem(status: number | null, error: ApiError | null): GraphProblem {
  if (status === null) {
    return { kind: "unreachable", title: "API unreachable", message: "The CiteHop API did not respond. Check that `make api` is running, then retry.", blocksTraversal: true };
  }
  switch (error?.error) {
    case "mariadb_unavailable":
      return { kind: "unavailable", title: "Database unavailable", message: "MariaDB did not answer. The graph, Search and Library all read from it; retry when it is back.", blocksTraversal: true };
    case "not_found":
      return { kind: "not_found", title: "Node not found", message: "This paper, author, concept or venue is not in the database.", blocksTraversal: false };
  }
  if (status === 422) {
    return { kind: "invalid", title: "Request rejected", message: error?.message ?? "The API rejected the graph parameters.", blocksTraversal: false };
  }
  return { kind: "other", title: "Graph request failed", message: error?.message ?? `The API answered with HTTP ${status}.`, blocksTraversal: false };
}

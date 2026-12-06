// Maps API failures (docs/API.md "Errors") to fixed, user-facing copy and a recovery action.
import type { ApiError } from "@/lib/api/client";

export type Recovery = "retry" | "keyword" | "search-again" | "wait";
export type Failure = { title: string; message: string; recovery: Recovery[] };

export function searchFailure(status: number | null, error: ApiError | null): Failure {
  switch (error?.error) {
    case "embedder_unavailable":
      return {
        title: "The embedding model is not available",
        message: "Meaning search needs the query embedding model on the API server. Keyword search does not.",
        recovery: ["keyword", "retry"],
      };
    case "mariadb_unavailable":
      return {
        title: "The database is unavailable",
        message: "MariaDB did not respond, so no papers could be retrieved. Start the database and try again.",
        recovery: ["retry"],
      };
    case "invalid_request":
      return { title: "The search request was rejected", message: error.message, recovery: ["retry"] };
  }
  if (status === 422) return { title: "The search request was rejected", message: "Check the query.", recovery: ["retry"] };
  if (status === null) {
    return { title: "The API is unreachable", message: "The CiteHop API did not respond. Check that it is running, then try again.", recovery: ["retry"] };
  }
  return { title: "Search failed", message: error?.message ?? `The API returned HTTP ${status}.`, recovery: ["retry"] };
}

export function answerFailure(status: number | null, error: ApiError | null): Failure {
  switch (error?.error) {
    case "generation_busy":
      return { title: "Another answer is being generated", message: "Only one answer is generated at a time. Try again when it finishes.", recovery: ["wait"] };
    case "unknown_papers":
      return {
        title: "These papers are not in the database",
        message: "Some of these papers could not be read, so they cannot be cited. Search again.",
        recovery: ["search-again"],
      };
    case "mariadb_unavailable":
      return { title: "The database is unavailable", message: "The abstracts could not be read from MariaDB. Your sources are still shown.", recovery: ["wait"] };
  }
  if (status === null) {
    return { title: "The API is unreachable", message: "No answer was received. Your sources are still shown.", recovery: ["wait"] };
  }
  return { title: "No answer was generated", message: error?.message ?? `The API returned HTTP ${status}.`, recovery: ["wait"] };
}

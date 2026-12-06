// Server-only: sample questions from the LitSearch dev split, served by GET /api/v1/questions.
// The API never serves test questions, so the UI cannot be tuned against them.
import { api } from "@/lib/api/client";
import { load } from "@/lib/api/load";

export type Example = { id: number; question: string; kind: "specific" | "broad" };

export async function loadDevExamples(): Promise<Example[] | null> {
  const result = await load(() => api.GET("/api/v1/questions", { params: { query: { limit: 6 } } }));
  return result.ok ? result.data : null;
}

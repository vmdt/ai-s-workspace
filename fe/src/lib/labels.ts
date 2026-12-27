import { createServerApi, unexpectedAnswer } from "@/lib/api/server";
import type { components } from "@/lib/api/schema";

/** A category or a tag. */
export type Label = { id: string; name: string };
export type CountedLabel = Label & { keywordCount: number };

const collator = new Intl.Collator("vi");

/** A copy, in Vietnamese alphabetical order. */
export function sortByName<T extends { name: string }>(items: T[]): T[] {
  return [...items].sort((a, b) => collator.compare(a.name, b.name));
}

function toCountedLabel({
  id,
  name,
  keyword_count,
}: components["schemas"]["CategoryResponse" | "TagResponse"]): CountedLabel {
  return { id, name, keywordCount: keyword_count };
}

/** The signed-in user's categories: the backend reads the user from the session. */
export async function listCategories(): Promise<{
  items: CountedLabel[];
  uncategorizedCount: number;
}> {
  const api = await createServerApi();
  const { data, response } = await api.GET("/api/categories");
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/categories", response);
  }
  return {
    items: sortByName(data.items.map(toCountedLabel)),
    uncategorizedCount: data.uncategorized_count,
  };
}

/** Returns null alike for a missing, malformed or someone else's ID. */
export async function getCategory(id: string): Promise<{
  id: string;
  name: string;
  keywords: { id: string; text: string; createdAt: Date }[];
} | null> {
  const api = await createServerApi();
  const { data, response } = await api.GET("/api/categories/{category_id}", {
    params: { path: { category_id: id } },
  });
  if (response.status === 404) return null;
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/categories/{category_id}", response);
  }
  return {
    id: data.id,
    name: data.name,
    keywords: data.keywords.map(({ id, text, created_at }) => ({
      id,
      text,
      createdAt: new Date(created_at),
    })),
  };
}

/** The signed-in user's tags. */
export async function listTags(): Promise<CountedLabel[]> {
  const api = await createServerApi();
  const { data, response } = await api.GET("/api/tags");
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/tags", response);
  }
  return sortByName(data.items.map(toCountedLabel));
}

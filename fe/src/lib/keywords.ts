import { createServerApi, unexpectedAnswer } from "@/lib/api/server";
import type { components } from "@/lib/api/schema";
import { type Label, sortByName } from "@/lib/labels";

export type Keyword = {
  id: string;
  text: string;
  createdAt: Date;
  studyStatus: components["schemas"]["KeywordResponse"]["study_status"];
};

export type KeywordDetail = Keyword & {
  category: Label | null;
  tags: Label[];
};

function toKeyword({
  id,
  text,
  created_at,
  study_status,
}: components["schemas"]["KeywordResponse"]): Keyword {
  return {
    id,
    text,
    createdAt: new Date(created_at),
    studyStatus: study_status,
  };
}

/** The signed-in user's keywords: the backend reads the user from the session. */
export async function listKeywords(): Promise<Keyword[]> {
  const api = await createServerApi();
  const { data, response } = await api.GET("/api/keywords");
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/keywords", response);
  }
  return data.items.map(toKeyword);
}

/** Returns null alike for a missing, malformed or someone else's ID. */
export async function getKeyword(
  id: string,
): Promise<KeywordDetail | null> {
  const api = await createServerApi();
  const { data, response } = await api.GET("/api/keywords/{keyword_id}", {
    params: { path: { keyword_id: id } },
  });
  if (response.status === 404) return null;
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/keywords/{keyword_id}", response);
  }
  return {
    ...toKeyword(data),
    category: data.category,
    tags: sortByName(data.tags),
  };
}

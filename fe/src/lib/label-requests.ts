import { api } from "./api/browser";

export type LabelKind = "category" | "tag";

export type LabelProblem =
  | "empty"
  | "too-long"
  | "duplicate"
  | "refused"
  | "gone"
  | "signed-out"
  | "not-saved";

const maxNameLength = 50;

function normalize(name: string): string {
  return name
    .normalize("NFC")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase()
    .normalize("NFC");
}

// The row for keywords without a category has this name, so no category may.
const reservedCategoryName = normalize("Chưa phân loại");

/** The problems that can be found before sending anything. */
export function findNameProblem(
  kind: LabelKind,
  name: string,
): "empty" | "too-long" | "duplicate" | null {
  const trimmed = name.trim();
  if (!trimmed) return "empty";
  // Code points, so a character outside the basic plane counts once.
  if ([...trimmed].length > maxNameLength) return "too-long";
  if (kind === "category" && normalize(trimmed) === reservedCategoryName) {
    return "duplicate";
  }
  return null;
}

const problemsByStatus: Partial<Record<number, LabelProblem>> = {
  401: "signed-out",
  404: "gone",
  409: "duplicate",
  422: "refused",
};

const timeout = () => AbortSignal.timeout(10_000);

/** Null means saved: only the documented success status counts. */
async function send(
  success: 200 | 201 | 204,
  request: () => Promise<{ data?: { name?: unknown }; response: Response }>,
): Promise<LabelProblem | null> {
  try {
    const { data, response } = await request();
    if (response.status !== success) {
      return problemsByStatus[response.status] ?? "not-saved";
    }
    // A Wi-Fi sign-in page may answer with HTML, so check what arrived.
    if (success === 204 || typeof data?.name === "string") return null;
  } catch {
    // A network error, a timeout or a body that is not JSON.
  }
  return "not-saved";
}

export async function createLabel(
  kind: LabelKind,
  name: string,
): Promise<LabelProblem | null> {
  const problem = findNameProblem(kind, name);
  if (problem) return problem;
  const body = { name: name.trim() };
  return send(201, () =>
    kind === "category"
      ? api.POST("/api/categories", { body, signal: timeout() })
      : api.POST("/api/tags", { body, signal: timeout() }),
  );
}

export async function renameLabel(
  kind: LabelKind,
  id: string,
  name: string,
): Promise<LabelProblem | null> {
  const problem = findNameProblem(kind, name);
  if (problem) return problem;
  const body = { name: name.trim() };
  return send(200, () =>
    kind === "category"
      ? api.PATCH("/api/categories/{category_id}", {
          params: { path: { category_id: id } },
          body,
          signal: timeout(),
        })
      : api.PATCH("/api/tags/{tag_id}", {
          params: { path: { tag_id: id } },
          body,
          signal: timeout(),
        }),
  );
}

export async function deleteLabel(
  kind: LabelKind,
  id: string,
): Promise<LabelProblem | null> {
  return send(204, () =>
    kind === "category"
      ? api.DELETE("/api/categories/{category_id}", {
          params: { path: { category_id: id } },
          signal: timeout(),
        })
      : api.DELETE("/api/tags/{tag_id}", {
          params: { path: { tag_id: id } },
          signal: timeout(),
        }),
  );
}

/** A null category makes the keyword uncategorized. */
export async function setCategory(
  keywordId: string,
  categoryId: string | null,
): Promise<LabelProblem | null> {
  return send(204, () =>
    api.PUT("/api/keywords/{keyword_id}/category", {
      params: { path: { keyword_id: keywordId } },
      body: { category_id: categoryId },
      signal: timeout(),
    }),
  );
}

export async function addTag(
  keywordId: string,
  tagId: string,
): Promise<LabelProblem | null> {
  return send(204, () =>
    api.PUT("/api/keywords/{keyword_id}/tags/{tag_id}", {
      params: { path: { keyword_id: keywordId, tag_id: tagId } },
      signal: timeout(),
    }),
  );
}

export async function removeTag(
  keywordId: string,
  tagId: string,
): Promise<LabelProblem | null> {
  return send(204, () =>
    api.DELETE("/api/keywords/{keyword_id}/tags/{tag_id}", {
      params: { path: { keyword_id: keywordId, tag_id: tagId } },
      signal: timeout(),
    }),
  );
}

export function labelMessage(kind: LabelKind, problem: LabelProblem): string {
  const messages: Record<LabelProblem, string> = {
    empty: `Nhập tên ${kind}.`,
    "too-long": "Tên dài tối đa 50 ký tự.",
    duplicate: `Đã có ${kind} này. Tên không phân biệt chữ hoa và chữ thường.`,
    refused: "Tên này có ký tự không dùng được. Sửa lại rồi thử lại.",
    gone: "Mục này không còn nữa. Tải lại trang để xem danh sách mới.",
    "signed-out": "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
    "not-saved": "Chưa lưu được thay đổi. Kiểm tra kết nối rồi thử lại.",
  };
  return messages[problem];
}

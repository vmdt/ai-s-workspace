import { expect, test } from "vitest";
import { signInErrorMessage } from "@/app/sign-in/messages";

const failed = "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại.";

test.each([
  [
    { status: 400, code: "INVALID_INPUT", field: "email" },
    "Email chưa đúng định dạng.",
  ],
  [
    { status: 429 },
    "Bạn đã thử quá nhiều lần. Hãy đợi một phút rồi thử lại.",
  ],
  [{ status: 401 }, "Email hoặc mật khẩu không đúng."],
  [{ status: 403 }, failed],
  [{ status: 500 }, failed],
  [{ status: 400, code: "INVALID_INPUT" }, failed],
  [{}, failed],
])("explains %j", (error, message) => {
  expect(signInErrorMessage(error)).toBe(message);
});

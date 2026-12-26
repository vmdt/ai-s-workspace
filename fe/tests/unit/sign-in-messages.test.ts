import { expect, test } from "vitest";
import { signInErrorMessage } from "@/app/sign-in/messages";

test.each([
  [{ status: 401 }, "Email hoặc mật khẩu không đúng."],
  [
    { status: 400, code: "PASSWORD_TOO_LONG" },
    "Email hoặc mật khẩu không đúng.",
  ],
  [{ status: 400, code: "INVALID_EMAIL" }, "Email chưa đúng định dạng."],
  [
    { status: 429 },
    "Bạn đã thử quá nhiều lần. Hãy đợi một phút rồi thử lại.",
  ],
  [{ status: 500 }, "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại."],
  [{}, "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại."],
])("explains %j", (error, message) => {
  expect(signInErrorMessage(error)).toBe(message);
});

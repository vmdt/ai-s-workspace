export const invalidEmail = "Email chưa đúng định dạng.";

export function signInErrorMessage(error: {
  status?: number;
  code?: string;
  field?: string;
}): string {
  if (error.code === "INVALID_INPUT" && error.field === "email") {
    return invalidEmail;
  }
  if (error.status === 429) {
    return "Bạn đã thử quá nhiều lần. Hãy đợi một phút rồi thử lại.";
  }
  if (error.status === 401) return "Email hoặc mật khẩu không đúng.";
  return "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại.";
}

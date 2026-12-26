const format = new Intl.DateTimeFormat("vi-VN", {
  dateStyle: "medium",
  timeZone: "Asia/Ho_Chi_Minh",
});

export function formatDate(date: Date): string {
  return format.format(date);
}

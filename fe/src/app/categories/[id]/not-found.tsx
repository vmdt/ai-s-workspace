import { NotFoundMessage } from "@/components/not-found-message";

export default function CategoryNotFound() {
  return (
    <NotFoundMessage href="/categories" label="Về category và tag">
      Không tìm thấy category này.
    </NotFoundMessage>
  );
}

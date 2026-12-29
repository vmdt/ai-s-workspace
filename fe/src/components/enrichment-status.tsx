import { type Enrichment, enrichmentLabel } from "@/lib/enrichment";

// Outlined, with an icon, so that its shape tells it from the study status.
const looks: Record<Enrichment["state"], { color: string; icon: string }> = {
  queued: {
    color: "text-muted",
    icon: "M8 1.75a6.25 6.25 0 1 0 0 12.5a6.25 6.25 0 1 0 0-12.5M8 4.75V8l2.25 1.5",
  },
  processing: {
    color: "text-info",
    icon: "M8 1.75A6.25 6.25 0 1 1 1.75 8",
  },
  succeeded: {
    color: "text-primary",
    icon: "M2.75 8.5l3.5 3.5l7-7.5",
  },
  failed: {
    color: "text-danger",
    icon: "M8 1.75a6.25 6.25 0 1 0 0 12.5a6.25 6.25 0 1 0 0-12.5M8 4.75v3.75M8 11v.05",
  },
};

export function EnrichmentStatus({ enrichment }: { enrichment: Enrichment }) {
  const { state } = enrichment;
  return (
    <span
      className={`inline-flex flex-none items-center gap-1.25 rounded-full border border-line bg-white py-0.5 pr-2.25 pl-1.5 text-[13px] leading-[18px] font-medium whitespace-nowrap ${looks[state].color}`}
    >
      <svg
        width="14"
        height="14"
        viewBox="0 0 16 16"
        fill="none"
        aria-hidden="true"
        className={`flex-none ${state === "processing" ? "motion-safe:animate-[spin_1.6s_linear_infinite]" : ""}`}
      >
        <path
          d={looks[state].icon}
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span>
        <span className="sr-only">Tiến độ AI: </span>
        {enrichmentLabel(enrichment)}
      </span>
    </span>
  );
}

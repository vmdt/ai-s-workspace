import { EnrichmentStatus } from "@/components/enrichment-status";
import {
  type Enrichment,
  enrichmentDetail,
  siteName,
  type Summary,
} from "@/lib/enrichment";

/** The AI's definition of a keyword with its sources, or how far the run is. */
export function Definition({
  enrichment,
  summary,
}: {
  enrichment: Enrichment;
  summary: Summary | null;
}) {
  const written = enrichment.state === "succeeded" ? summary : null;

  return (
    <section
      aria-labelledby="keyword-definition"
      className="flex w-full max-w-[640px] min-w-0 flex-col gap-2.5 rounded-xl border border-line bg-white p-4"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h2
          id="keyword-definition"
          className="w-fit rounded text-lg leading-[26px] font-bold"
        >
          Định nghĩa
        </h2>
        {written && (
          <span className="flex-none text-sm font-medium text-muted">
            AI viết
          </span>
        )}
      </div>
      {written ? (
        <>
          <p className="text-[15px] leading-[25px] wrap-anywhere">
            {written.definition}
          </p>
          <h3
            id="keyword-sources"
            className="mt-1.5 border-t border-line pt-3.5 text-sm font-semibold"
          >
            Nguồn
          </h3>
          <ol
            aria-labelledby="keyword-sources"
            className="list-decimal pl-5.5 text-[15px] leading-[22px] marker:text-muted marker:tabular-nums"
          >
            {written.sources.map(({ title, url }, index) => (
              <li key={index}>
                <a
                  href={url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block rounded py-1"
                >
                  <span className="block font-semibold text-primary underline underline-offset-2 wrap-anywhere">
                    {title}
                  </span>{" "}
                  <span className="block text-sm leading-5 text-muted wrap-anywhere">
                    {siteName(url)}
                  </span>
                </a>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 py-1">
          <EnrichmentStatus enrichment={enrichment} />
          <p className="min-w-0 text-[15px] leading-[22px]">
            {enrichmentDetail(enrichment)}
          </p>
        </div>
      )}
    </section>
  );
}

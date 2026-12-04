import { useEffect, useState } from "react";
import type { Publication } from "@edu/api-client";
import { PUBLICATION_STATUS_LABEL } from "./format";

export function publicationStatus(publication: Publication, now: number) {
  if (publication.status === "PUBLISHED") {
    if (Date.parse(publication.window_end ?? "") <= now) return { label: "已截止", tone: "warn" } as const;
    if (Date.parse(publication.window_start ?? "") > now) return { label: "待开放", tone: "blue" } as const;
    return { label: "进行中", tone: "good" } as const;
  }
  const status = publication.status as string;
  const tone = ["FAILED", "PUBLISH_FAILED"].includes(status) ? "bad"
    : ["DRAFT", "PRECHECK", "READY"].includes(status) ? "warn" : "neutral";
  return { label: PUBLICATION_STATUS_LABEL[status] ?? status, tone } as const;
}

export function usePublicationClock(publications: readonly Publication[]) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const next = publications.reduce((earliest, publication) => {
      if (publication.status !== "PUBLISHED") return earliest;
      for (const value of [publication.window_start, publication.window_end]) {
        const time = Date.parse(value ?? "");
        if (time > now && time < earliest) earliest = time;
      }
      return earliest;
    }, Infinity);
    if (!Number.isFinite(next)) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.min(2_147_483_647, Math.max(0, next - Date.now())));
    return () => window.clearTimeout(timer);
  }, [now, publications]);
  return now;
}

import { act, renderHook } from "@testing-library/react";
import type { Publication } from "@edu/api-client";
import { expect, it, vi } from "vitest";
import { publicationStatus, usePublicationClock } from "./publication-status";

const publication = {
  status: "PUBLISHED",
  window_start: "2026-12-03T05:00:00Z",
  window_end: "2026-12-03T06:00:00Z",
} as Publication;

it("updates an open page at the exact opening and closing boundaries", () => {
  vi.useFakeTimers();
  try {
    vi.setSystemTime(new Date(publication.window_start!).getTime() - 1);
    const { result, unmount } = renderHook(() => usePublicationClock([publication]));
    expect(publicationStatus(publication, result.current).label).toBe("待开放");
    act(() => { vi.advanceTimersByTime(1); });
    expect(publicationStatus(publication, result.current).label).toBe("进行中");
    act(() => { vi.advanceTimersByTime(3_600_000); });
    expect(publicationStatus(publication, result.current).label).toBe("已截止");
    unmount();
  } finally { vi.useRealTimers(); }
});

it("preserves explicit publication states after the deadline", () => {
  const after = new Date(publication.window_end!).getTime() + 1;
  expect(publicationStatus({ ...publication, status: "CLOSED" }, after).label).toBe("已关闭");
  expect(publicationStatus({ ...publication, status: "WITHDRAWN" }, after).label).toBe("已撤回");
  expect(publicationStatus({ ...publication, status: "DRAFT" }, after).label).toBe("草稿");
});

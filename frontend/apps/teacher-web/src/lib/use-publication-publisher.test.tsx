import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { teachingApi, type Publication } from "@edu/api-client";
import { usePublicationPublisher } from "./use-publication-publisher";

vi.mock("@edu/api-client", () => ({ teachingApi: { publishPublication: vi.fn() } }));
afterEach(() => vi.resetAllMocks());
const draft = { public_id: "draft-1", row_version: "1" } as Publication;

it("reuses one in-flight request and its key after a lost response; new draft stays independent", async () => {
  const { result } = renderHook(() => usePublicationPublisher("course"));
  let reject!: (error: Error) => void;
  vi.mocked(teachingApi.publishPublication).mockImplementationOnce(() => new Promise((_, fail) => { reject = fail; }));
  const first = result.current(draft, ["second", "first"]);
  const duplicate = result.current(draft, ["first", "second"]);
  expect(duplicate).toBe(first);
  expect(teachingApi.publishPublication).toHaveBeenCalledTimes(1);
  const key = vi.mocked(teachingApi.publishPublication).mock.calls[0]![4];
  expect(vi.mocked(teachingApi.publishPublication).mock.calls[0]![3]).toEqual(["first", "second"]);
  await act(async () => { reject(new Error("lost response")); await expect(first).rejects.toThrow("lost response"); });
  vi.mocked(teachingApi.publishPublication).mockResolvedValue({ ...draft, status: "PUBLISHED" });
  await result.current(draft, ["second", "first"]);
  expect(vi.mocked(teachingApi.publishPublication).mock.calls[1]![4]).toBe(key);
  await result.current({ ...draft, public_id: "new-draft" }, ["enrollment"]);
  expect(vi.mocked(teachingApi.publishPublication).mock.calls[2]![4]).not.toBe(key);
});

it("refuses an empty audience before issuing a request", async () => {
  const { result } = renderHook(() => usePublicationPublisher("course"));
  await expect(result.current(draft, [])).rejects.toThrow("至少选择一名学生");
  expect(teachingApi.publishPublication).not.toHaveBeenCalled();
});

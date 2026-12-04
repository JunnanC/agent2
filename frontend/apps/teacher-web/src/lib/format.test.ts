import { expect, it } from "vitest";
import { REVIEW_STATUS_LABEL, apiErrorMessage } from "./format";

it("maps every review status shown in the review list to a business label", () => {
  expect(REVIEW_STATUS_LABEL.DECIDED).toBe("已完成评审");
  expect(REVIEW_STATUS_LABEL.APPROVED).toBe("已通过");
  expect(REVIEW_STATUS_LABEL.RETURNED).toBe("已退回");
});

it("explains which environment resource must be corrected", () => {
  expect(apiErrorMessage({ payload: { message: "资源当前状态不允许该操作", detail: { environment: "runtime_not_enabled" } } })).toContain("运行时已停用");
  expect(apiErrorMessage({ payload: { detail: { environment: "image_not_approved" } } })).toContain("重新选择已审批镜像");
  expect(apiErrorMessage({ payload: { detail: { environment: "runtime_capacity_exceeded" } } })).toContain("超过运行节点容量");
});

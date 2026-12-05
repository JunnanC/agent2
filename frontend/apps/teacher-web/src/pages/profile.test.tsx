import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { meApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { Profile } from "./profile";

const reload = vi.fn();
vi.mock("@/app/session", () => ({ useSession: () => ({ loading: false, reload, me: {
  public_id: "teacher", display_name: "张老师", username: "zhang", email: "zhang@example.edu", row_version: "7",
  teacher_qualification: "ACTIVE",
} }) }));
vi.mock("@edu/api-client", () => ({ meApi: { updateProfile: vi.fn(async () => ({})) } }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("saves the teacher name with the current row version and refreshes the session", async () => {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><ToastProvider><Profile /></ToastProvider></QueryClientProvider>);
  expect(screen.getByLabelText("邮箱")).toHaveValue("zhang@example.edu");
  expect(screen.getByText("教师资格：已认证")).toBeVisible();
  fireEvent.change(screen.getByLabelText("显示名称"), { target: { value: " 张明远 " } });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  await waitFor(() => expect(meApi.updateProfile).toHaveBeenCalledWith({ display_name: "张明远" }, "7"));
  await waitFor(() => expect(reload).toHaveBeenCalledOnce());
  client.clear();
});

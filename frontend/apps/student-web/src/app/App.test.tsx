import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { meApi } from "@edu/api-client";
import { App } from "./App";
import { queryClient } from "./providers";

afterEach(() => { cleanup(); queryClient.clear(); vi.restoreAllMocks(); });

it.each([
  ["/register", "注册学生账号"],
  ["/verify-email?token=registration-token", "验证邮箱"],
])("keeps public registration route %s open without requesting a session", async (path, heading) => {
  window.history.replaceState({}, "", path);
  const retrieve = vi.spyOn(meApi, "retrieve").mockRejectedValue(new Error("未登录"));
  render(<App />);
  expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
  expect(retrieve).not.toHaveBeenCalled();
  expect(window.location.pathname).toBe(path.split("?")[0]);
});

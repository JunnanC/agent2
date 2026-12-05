import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { authFlow } from "@edu/auth-client";
import { Register } from "./register";

vi.mock("@edu/auth-client", () => ({
  authFlow: { register: vi.fn(), verifyEmail: vi.fn(), resendEmailCode: vi.fn() },
}));

beforeEach(() => vi.resetAllMocks());
afterEach(cleanup);

it("verifies a teacher email and explains the review state", async () => {
  vi.mocked(authFlow.verifyEmail).mockResolvedValue();
  render(<MemoryRouter initialEntries={["/verify-email"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("注册邮箱"), { target: { value: "teacher@example.edu" } });
  fireEvent.change(screen.getByLabelText("邮箱验证码"), { target: { value: "001234" } });
  fireEvent.click(screen.getByRole("button", { name: "完成验证" }));
  await waitFor(() => expect(authFlow.verifyEmail).toHaveBeenCalledWith("teacher@example.edu", "001234"));
  expect(await screen.findByText(/教师资格待管理员审核/)).toBeInTheDocument();
});


it("sends teacher details without a student number then accepts a code", async () => {
  vi.mocked(authFlow.register).mockResolvedValue();
  vi.mocked(authFlow.verifyEmail).mockResolvedValue();
  render(<MemoryRouter><Register /></MemoryRouter>);
  for (const [label, value] of [["邮箱", "teacher@example.edu"],
    ["姓名", "Teacher"], ["密码", "ValidPassword!234"]]) {
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
  }
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  expect(await screen.findByText(/验证邮件已发送/)).toBeInTheDocument();
  expect(authFlow.register).toHaveBeenCalledWith({ email: "teacher@example.edu",
    display_name: "Teacher", password: "ValidPassword!234" });
  fireEvent.change(screen.getByLabelText("邮箱验证码"), { target: { value: "000007" } });
  fireEvent.click(screen.getByRole("button", { name: "完成验证" }));
  expect(await screen.findByText(/教师资格待管理员审核/)).toBeInTheDocument();
});

it("accepts a Chinese username", async () => {
  render(<MemoryRouter><Register /></MemoryRouter>);
  for (const [label, value] of [["邮箱", "teacher@example.edu"], ["姓名", "项目二组"],
    ["密码", "ValidPassword!234"]]) {
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
  }
  vi.mocked(authFlow.register).mockResolvedValue();
  fireEvent.change(screen.getByLabelText("姓名"), { target: { value: "项目二组" } });
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  await waitFor(() => expect(authFlow.register).toHaveBeenCalledWith({ email: "teacher@example.edu",
    display_name: "项目二组", password: "ValidPassword!234" }));
});

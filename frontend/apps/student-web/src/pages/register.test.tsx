import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup } from "@testing-library/react";
import { authFlow } from "@edu/auth-client";
import { Register } from "./register";

vi.mock("@edu/auth-client", () => ({
  authFlow: { register: vi.fn(), verifyEmail: vi.fn(), resendEmailCode: vi.fn() },
}));

beforeEach(() => vi.resetAllMocks());
afterEach(cleanup);

it("submits student registration and shows the email step", async () => {
  vi.mocked(authFlow.register).mockResolvedValue();
  render(<MemoryRouter initialEntries={["/register"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("学号"), { target: { value: "002026001" } });
  fireEvent.change(screen.getByLabelText("姓名"), { target: { value: "Student" } });
  fireEvent.change(screen.getByLabelText("密码"), { target: { value: "ValidPassword!234" } });
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  await waitFor(() => expect(authFlow.register).toHaveBeenCalledWith({
    email: "student@example.edu",
    student_number: "002026001",
    display_name: "Student",
    password: "ValidPassword!234",
  }));
  expect(await screen.findByText(/验证邮件已发送/)).toBeInTheDocument();
});

it("requires a student number and explains that email login remains available", () => {
  render(<MemoryRouter><Register /></MemoryRouter>);
  expect(screen.getByLabelText("学号")).toBeRequired();
  expect(screen.getByText(/仍可使用邮箱登录/)).toBeInTheDocument();
  expect((screen.getByLabelText("学号") as HTMLInputElement).checkValidity()).toBe(false);
});

it("accepts a Chinese username", async () => {
  render(<MemoryRouter><Register /></MemoryRouter>);
  for (const [label, value] of [["邮箱", "student@example.edu"], ["学号", "002026001"],
    ["姓名", "项目二组"], ["密码", "ValidPassword!234"]]) {
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
  }
  vi.mocked(authFlow.register).mockResolvedValue();
  fireEvent.change(screen.getByLabelText("姓名"), { target: { value: "项目二组" } });
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  await waitFor(() => expect(authFlow.register).toHaveBeenCalledWith({ email: "student@example.edu",
    student_number: "002026001", display_name: "项目二组", password: "ValidPassword!234" }));
});

it("shows a used-number error and keeps entered registration details", async () => {
  vi.mocked(authFlow.register).mockRejectedValue({ payload: {
    code: "STUDENT_NUMBER_ALREADY_USED", message: "该学号已被其他账号使用",
  } });
  render(<MemoryRouter><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("学号"), { target: { value: "002026001" } });
  fireEvent.change(screen.getByLabelText("姓名"), { target: { value: "Student" } });
  fireEvent.change(screen.getByLabelText("密码"), { target: { value: "ValidPassword!234" } });
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("该学号已被其他账号使用");
  expect(screen.getByLabelText("邮箱")).toHaveValue("student@example.edu");
  expect(screen.getByLabelText("学号")).toHaveValue("002026001");
});

it("verifies email without resubmitting the student number", async () => {
  vi.mocked(authFlow.verifyEmail).mockResolvedValue();
  render(<MemoryRouter initialEntries={["/verify-email"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("注册邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("邮箱验证码"), { target: { value: "000007" } });
  fireEvent.click(screen.getByRole("button", { name: "完成验证" }));
  await waitFor(() => expect(authFlow.verifyEmail).toHaveBeenCalledWith("student@example.edu", "000007"));
  expect(await screen.findByText(/请使用邮箱和密码登录/)).toBeInTheDocument();
  expect(authFlow.register).not.toHaveBeenCalled();
});


it("preserves registration fields when returning from the code step", async () => {
  vi.mocked(authFlow.register).mockResolvedValue();
  render(<MemoryRouter><Register /></MemoryRouter>);
  for (const [label, value] of [["邮箱", "student@example.edu"], ["学号", "002026001"],
    ["姓名", "Student"], ["密码", "ValidPassword!234"]]) {
    fireEvent.change(screen.getByLabelText(label!), { target: { value } });
  }
  fireEvent.click(screen.getByRole("button", { name: "发送验证邮件" }));
  expect(await screen.findByRole("button", { name: "60 秒后可重发" })).toBeDisabled();
  expect(screen.getByLabelText("注册邮箱")).toHaveValue("student@example.edu");
  fireEvent.click(screen.getByRole("button", { name: "返回修改资料" }));
  expect(screen.getByLabelText("学号")).toHaveValue("002026001");
  expect(screen.getByLabelText("邮箱")).toHaveValue("student@example.edu");
});

it("resends on the standalone verification page and starts the cooldown", async () => {
  vi.mocked(authFlow.resendEmailCode).mockResolvedValue();
  render(<MemoryRouter initialEntries={["/verify-email"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("注册邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.click(screen.getByRole("button", { name: "重新发送验证码" }));
  await waitFor(() => expect(authFlow.resendEmailCode).toHaveBeenCalledWith("student@example.edu"));
  expect(await screen.findByRole("button", { name: "60 秒后可重发" })).toBeDisabled();
  expect(screen.getByLabelText("邮箱验证码")).toHaveAttribute("inputmode", "numeric");
});

it("keeps the code step after a wrong code and displays the server message", async () => {
  vi.mocked(authFlow.verifyEmail).mockRejectedValue({ payload: {
    code: "INVALID_VERIFICATION_CODE", message: "验证码错误或已过期，请检查或重新获取",
  } });
  render(<MemoryRouter initialEntries={["/verify-email"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("注册邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.change(screen.getByLabelText("邮箱验证码"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "完成验证" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("验证码错误或已过期");
  expect(screen.getByLabelText("邮箱验证码")).toHaveValue("123456");
});

it("uses the server retry time when resending is rate limited", async () => {
  vi.mocked(authFlow.resendEmailCode).mockRejectedValue({ payload: {
    code: "RATE_LIMITED", message: "请求过于频繁", detail: { retry_after: 120 },
  } });
  render(<MemoryRouter initialEntries={["/verify-email"]}><Register /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("注册邮箱"), { target: { value: "student@example.edu" } });
  fireEvent.click(screen.getByRole("button", { name: "重新发送验证码" }));
  expect(await screen.findByRole("button", { name: "120 秒后可重发" })).toBeDisabled();
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { meApi, type Me } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { useSession } from "@/app/session";
import { Profile } from "./profile";

vi.mock("@edu/api-client", () => ({ meApi: { updateProfile: vi.fn() } }));
vi.mock("@/app/session", () => ({ useSession: vi.fn() }));
vi.mock("@/components/notification-preferences", () => ({ NotificationPreferencesPanel: () => null }));

const me: Me = {
  public_id: "student", username: "student-login", email: "s@example.edu", display_name: "学生",
  student_number: null, account_status: "ACTIVE", row_version: "5", portal: "USER",
  eligible_portals: ["USER"], permissions: [],
};
const reload = vi.fn();
const clients: QueryClient[] = [];
function show() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  clients.push(client);
  return { ...render(<QueryClientProvider client={client}><ToastProvider><Profile /></ToastProvider></QueryClientProvider>), client };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(useSession).mockReturnValue({ me, loading: false, error: null, reload, logout: vi.fn() });
});
afterEach(() => { cleanup(); clients.splice(0).forEach(client => client.clear()); });

it("waits for profile data before showing an editable form", () => {
  vi.mocked(useSession).mockReturnValue({ me: undefined, loading: true, error: null, reload, logout: vi.fn() });
  const view = show();
  expect(screen.getByText("正在加载个人资料…")).toHaveAttribute("role", "status");
  expect(screen.queryByRole("button", { name: "保存修改" })).not.toBeInTheDocument();
  vi.mocked(useSession).mockReturnValue({ me, loading: false, error: null, reload, logout: vi.fn() });
  view.rerender(<QueryClientProvider client={view.client}><ToastProvider><Profile /></ToastProvider></QueryClientProvider>);
  expect(screen.getByLabelText("显示名称")).toHaveValue("学生");
  expect(screen.getByLabelText("邮箱")).toHaveValue("s@example.edu");
});

it("binds the number using the current version and immediately shows it as read only", async () => {
  vi.mocked(meApi.updateProfile).mockResolvedValue({ ...me, student_number: "002026a", row_version: "6" });
  show();
  fireEvent.change(screen.getByLabelText("学号"), { target: { value: "002026A" } });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  await waitFor(() => expect(meApi.updateProfile).toHaveBeenCalledWith({
    display_name: "学生", student_number: "002026A",
  }, "5"));
  const number = await screen.findByLabelText("学号（已绑定）");
  expect(number).toHaveValue("002026a");
  expect(number).toHaveAttribute("readonly");
  expect(reload).toHaveBeenCalledOnce();
});

it("keeps an existing number read only and omits it when changing the name", async () => {
  vi.mocked(useSession).mockReturnValue({ me: { ...me, student_number: "002026001" }, loading: false, error: null, reload, logout: vi.fn() });
  vi.mocked(meApi.updateProfile).mockResolvedValue({ ...me, student_number: "002026001", display_name: "新姓名", row_version: "6" });
  show();
  expect(screen.getByLabelText("学号（已绑定）")).toHaveAttribute("readonly");
  fireEvent.change(screen.getByLabelText("显示名称"), { target: { value: "新姓名" } });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  await waitFor(() => expect(meApi.updateProfile).toHaveBeenCalledWith({ display_name: "新姓名" }, "5"));
});

it("keeps the draft number and explains a collision", async () => {
  vi.mocked(meApi.updateProfile).mockRejectedValue({ payload: {
    code: "STUDENT_NUMBER_ALREADY_USED", message: "该学号已被其他账号使用",
  } });
  show();
  fireEvent.change(screen.getByLabelText("学号"), { target: { value: "2026001" } });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("该学号已被其他账号使用");
  expect(screen.getByLabelText("学号")).toHaveValue("2026001");
  expect(screen.getByLabelText("学号")).not.toHaveAttribute("readonly");
  expect(reload).not.toHaveBeenCalled();
});

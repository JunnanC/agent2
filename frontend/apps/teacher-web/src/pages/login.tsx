import { LoginForm } from "@edu/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { authFlow } from "@edu/auth-client";
import { meApi } from "@edu/api-client";
import { queryClient } from "@/app/providers";
import { keys } from "@edu/query-keys";

export function Login() {
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!identifier.trim() || !password) {
      setError("请输入账号与密码。");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await authFlow.initCsrf();
      await authFlow.login(identifier.trim(), password);
      const me = await meApi.retrieve();
      if (me.portal !== "TEACHING" && !me.eligible_portals.includes("TEACHING")) {
        setError("此账号没有教师门户资格；请使用完成教师认证的账号，或走资格申请流程。");
        return;
      }
      queryClient.clear();
      queryClient.setQueryData(keys.me(), me);
      navigate("/", { replace: true });
    } catch (caught) {
      const status = (caught as { status?: number }).status;
      setError(status === 403
        ? "教师资格仍在审核中或未获批准。"
        : "登录失败，请确认账号密码或稍后重试。");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <LoginForm
      portal="教师门户"
      title="登录教师门户"
      identifierId="t-identifier"
      identifierLabel="账号 / 邮箱"
      passwordId="t-password"
      identifier={identifier}
      password={password}
      onIdentifierChange={setIdentifier}
      onPasswordChange={setPassword}
      onSubmit={submit}
      submitting={submitting}
      error={error}
      footer={<><Link to="/forgot-password">找回密码</Link>{" · "}<Link to="/register">注册教师账号</Link></>}
    />
  );
}

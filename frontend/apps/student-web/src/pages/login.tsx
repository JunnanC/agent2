import { LoginForm } from "@edu/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { authFlow } from "@edu/auth-client";
import { queryClient, meApiFn } from "@/app/api";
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
      queryClient.clear();
      const me = await meApiFn();
      if (me.portal !== "USER" && !me.eligible_portals.includes("USER")) {
        setError("此账号属于教师或平台门户，请通过对应门户登录。");
        return;
      }
      queryClient.setQueryData([...keys.me(), "current"], me);
      queryClient.invalidateQueries();
      navigate("/", { replace: true });
    } catch (caught) {
      const status = (caught as { status?: number }).status;
      setError(status === 401
        ? "账号或密码不正确，请重试。"
        : "登录失败，请稍后重试。");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <LoginForm
      portal="学生门户"
      title="登录学生门户"
      identifierId="login-identifier"
      identifierLabel="邮箱 / 账号 / 学号"
      passwordId="login-password"
      identifier={identifier}
      password={password}
      onIdentifierChange={setIdentifier}
      onPasswordChange={setPassword}
      onSubmit={submit}
      submitting={submitting}
      error={error}
      footer={<><Link to="/forgot-password">找回密码</Link>{" · "}<Link to="/activate">激活导入账号</Link>{" · "}<Link to="/register">注册学生账号</Link></>}
    />
  );
}

import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError, authFlow } from "@edu/auth-client";
import { PlatformMark } from "@edu/ui";

export function ActivateStudent() {
  const [pending, setPending] = useState(false);
  const [activated, setActivated] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = String(data.get("password"));
    if (password !== data.get("confirmation")) { setError("两次输入的密码不一致。"); return; }
    setPending(true);
    setError("");
    try {
      await authFlow.initCsrf();
      await authFlow.activateStudent({ student_number: String(data.get("student_number")).trim(), code: String(data.get("code")).trim(), password });
      setActivated(true);
    } catch (reason) {
      setError(reason instanceof ApiError && reason.payload?.code === "PASSWORD_INVALID" ? "密码至少 12 位，且需同时包含字母和非字母字符。" :
        reason instanceof ApiError && reason.status === 429 ? "尝试次数过多，请稍后重试。" :
        reason instanceof ApiError && reason.status < 500 ? "学号或激活码不正确，或激活码已使用、过期。" : "暂时无法激活，请稍后重试。");
    } finally { setPending(false); }
  }

  return <div className="auth-shell portal-login">
    <form className="auth-card" onSubmit={submit}>
      <div className="auth-brand"><span className="brand-mark"><PlatformMark size={26} /></span>
        <span className="brand-name">实验教学平台</span><span className="auth-portal">学生门户</span></div>
      <h1>激活导入账号</h1>
      {activated ? <p role="status">账号已激活，请用学号和新密码登录。</p> : <>
        <label className="form-label" htmlFor="activation-number">学号</label>
        <input className="field" id="activation-number" name="student_number" autoComplete="username" required maxLength={32} />
        <label className="form-label" htmlFor="activation-code">教师发放的激活码</label>
        <input className="field" id="activation-code" name="code" autoComplete="off" spellCheck={false} required maxLength={128} />
        <label className="form-label" htmlFor="activation-password">新密码</label>
        <input className="field" id="activation-password" name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={256} />
        <label className="form-label" htmlFor="activation-confirmation">确认新密码</label>
        <input className="field" id="activation-confirmation" name="confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={256} />
        {error && <p className="field-error" role="alert">{error}</p>}
        <button className="btn primary" type="submit" disabled={pending}>{pending ? "正在激活…" : "激活账号"}</button>
      </>}
      <div className="auth-footer"><Link to="/login">返回登录</Link></div>
    </form>
  </div>;
}

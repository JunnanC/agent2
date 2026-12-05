import { PlatformMark } from "@edu/ui";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { authFlow } from "@edu/auth-client";

export function Register() {
  const location = useLocation();
  const [verifying, setVerifying] = useState(location.pathname === "/verify-email");
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [error, setError] = useState("");
  const emailInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const tick = () => setRemaining(Math.max(0, Math.ceil((deadline - Date.now()) / 1000)));
    tick();
    if (!deadline) return;
    const timer = window.setInterval(tick, 250);
    return () => window.clearInterval(timer);
  }, [deadline]);

  const cooldown = (seconds = 60) => {
    setRemaining(seconds);
    setDeadline(Date.now() + seconds * 1000);
  };

  const showError = (reason: unknown) => {
    const payload = (reason as { payload?: { code?: string; message?: string; detail?: unknown } })?.payload;
    const detail = payload?.detail;
    const retryAfter = detail && typeof detail === "object" && "retry_after" in detail
      && typeof detail.retry_after === "number" ? detail.retry_after : undefined;
    if (payload?.code === "RATE_LIMITED") cooldown(retryAfter ?? 60);
    const detailMessage = detail && typeof detail === "object"
      ? Object.values(detail as Record<string, unknown>)
        .flatMap((value) => Array.isArray(value) ? value : [value])
        .find((value): value is string => typeof value === "string")
      : undefined;
    setError(detailMessage ?? payload?.message ?? "操作未完成，请检查网络后重试。");
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    setSubmitting(true);
    setError("");
    try {
      if (verifying) {
        await authFlow.verifyEmail(email.trim(), code);
        setDone(true);
        setCode("");
        form.reset();
      } else {
        const values = Object.fromEntries(new FormData(form)) as {
          email: string; display_name: string; password: string; student_number?: string;
        };
        await authFlow.register(values);
        setEmail(values.email.trim());
        setSent(true);
        setVerifying(true);
        cooldown();
      }
    } catch (reason) {
      showError(reason);
    } finally {
      setSubmitting(false);
    }
  };

  const resend = async () => {
    if (!emailInput.current?.reportValidity()) return;
    setSubmitting(true);
    setError("");
    try {
      await authFlow.resendEmailCode(email.trim());
      setSent(true);
      setCode("");
      cooldown();
    } catch (reason) {
      showError(reason);
    } finally {
      setSubmitting(false);
    }
  };

  return <div className="auth-shell">
    <form className="auth-card" onSubmit={submit}>
      <div className="auth-brand">
        <span className="brand-mark"><PlatformMark size={26} /></span>
        <span className="brand-name">实验教学平台</span>
        <span className="auth-portal">学生门户</span>
      </div>
      <h1>{verifying ? "验证邮箱" : "注册学生账号"}</h1>
      {done ? <p className="auth-hint" role="status">邮箱验证成功，请使用邮箱和密码登录。</p> : null}
      <fieldset hidden={verifying || done} disabled={verifying || done || submitting}
        style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>

        <label className="form-label" htmlFor="student-email">邮箱</label>
        <input className="field" id="student-email" name="email" type="email" autoComplete="email" required />
        <label className="form-label" htmlFor="student-number">学号</label>
        <input className="field" id="student-number" name="student_number" required minLength={3} maxLength={32}
          pattern={"[A-Za-z0-9._\\-]{3,32}"} autoCapitalize="none" spellCheck={false} aria-describedby="student-number-help" />
        <p className="auth-hint" id="student-number-help">用于教师按学号导入课程，仍可使用邮箱登录。请填写本人学号，绑定后不可自行修改。</p>
        <label className="form-label" htmlFor="student-name">姓名</label>
        <input className="field" id="student-name" name="display_name" minLength={1} maxLength={32} required
          aria-describedby="student-name-help" />
        <p className="auth-hint" id="student-name-help">姓名同时作为登录账号，支持中文、字母、数字、点、下划线或短横线。</p>
        <label className="form-label" htmlFor="student-password">密码</label>
        <input className="field" id="student-password" name="password" type="password" autoComplete="new-password" minLength={12} required />
      </fieldset>
      <fieldset hidden={!verifying || done} disabled={!verifying || done || submitting}
        style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <p className="auth-hint" role="status">{sent
          ? "验证邮件已发送，请查收并输入六位验证码，5 分钟内有效。"
          : "请输入注册邮箱和邮件中的六位验证码。旧验证链接已停用，请重新获取验证码。"}</p>
        <label className="form-label" htmlFor="student-verification-email">注册邮箱</label>
        <input ref={emailInput} className="field" id="student-verification-email" type="email"
          name="verification_email" autoComplete="email" required readOnly={sent}
          value={email} onChange={(event) => setEmail(event.target.value)} />
        <label className="form-label" htmlFor="student-code">邮箱验证码</label>
        <input className="field" id="student-code" name="code" type="text" inputMode="numeric"
          autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required
          aria-describedby="student-code-help" value={code} onChange={(event) => setCode(event.target.value)} />
        <p className="auth-hint" id="student-code-help">请输入六位数字，重新发送后旧验证码失效。</p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
          <button className="btn" type="button" disabled={submitting || remaining > 0} onClick={resend}>
            {remaining > 0 ? `${remaining} 秒后可重发` : "重新发送验证码"}
          </button>
          <button className="btn" type="button" disabled={submitting} onClick={() => {
            setVerifying(false); setSent(false); setCode(""); setError("");
          }}>返回修改资料</button>
        </div>
      </fieldset>
      {error ? <p className="field-error" role="alert">{error}</p> : null}
      {!done ? <button className="btn primary" type="submit" style={{ marginTop: 6 }} disabled={submitting}>
        {submitting ? "处理中…" : verifying ? "完成验证" : "发送验证邮件"}
      </button> : null}
      <div className="auth-footer" style={{ display: "flex", flexWrap: "wrap", gap: 16 }}><Link to="/login">返回登录</Link>{!verifying && !done
        ? <Link to="/verify-email" onClick={() => { setVerifying(true); setError(""); }}>已有验证码</Link> : null}</div>
    </form>
  </div>;
}

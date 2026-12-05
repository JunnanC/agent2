import { PlatformMark } from "@edu/ui";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { authFlow } from "@edu/auth-client";

export function ForgotPassword() {
  const navigate = useNavigate();
  const [email, setEmail] = useState(""); const [code, setCode] = useState(""); const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const startCooldown = () => { setCooldown(60); const timer = window.setInterval(() => setCooldown(value => { if (value <= 1) { window.clearInterval(timer); return 0; } return value - 1; }), 1000); };
  const submit = async (event: FormEvent) => { event.preventDefault(); setBusy(true); setError(""); try {
    if (!sent) { await authFlow.requestPasswordReset(email.trim()); setSent(true); startCooldown(); }
    else { await authFlow.confirmPasswordReset(email.trim(), code, password); navigate("/login", { replace: true, state: { message: "密码已重置，请使用新密码登录。" } }); }
  } catch (reason) { setError((reason as { payload?: { message?: string } })?.payload?.message ?? "操作未完成，请稍后重试。"); } finally { setBusy(false); } };
  return <div className="auth-shell"><form className="auth-card" onSubmit={submit}>
    <div className="auth-brand"><span className="brand-mark"><PlatformMark size={26} /></span><span className="brand-name">实验教学平台</span><span className="auth-portal">管理控制台</span></div>
    <h1>找回密码</h1><p className="auth-hint">{sent ? "验证码已发送，请输入验证码和新密码。" : "输入注册邮箱，我们会发送验证码。"}</p>
    <label className="form-label" htmlFor="forgot-email">邮箱</label><input className="field" id="forgot-email" type="email" required value={email} onChange={e => setEmail(e.target.value)} readOnly={sent} />
    {sent ? <><label className="form-label" htmlFor="forgot-code">邮箱验证码</label><input className="field" id="forgot-code" inputMode="numeric" pattern="[0-9]{6}" minLength={6} maxLength={6} required value={code} onChange={e => setCode(e.target.value)} /><label className="form-label" htmlFor="forgot-password">新密码</label><input className="field" id="forgot-password" type="password" minLength={12} required value={password} onChange={e => setPassword(e.target.value)} /></> : null}
    {sent ? <button className="btn" type="button" disabled={busy || cooldown > 0} onClick={async () => { setBusy(true); setError(""); try { await authFlow.resendPasswordReset(email.trim()); startCooldown(); } catch (reason) { setError((reason as { payload?: { message?: string } })?.payload?.message ?? "验证码发送失败，请稍后重试。"); } finally { setBusy(false); } }}>{cooldown > 0 ? `${cooldown} 秒后可重发` : "重新发送验证码"}</button> : null}
    {error ? <p className="field-error" role="alert">{error}</p> : null}<button className="btn primary" type="submit" disabled={busy}>{busy ? "处理中…" : sent ? "重置密码" : "发送验证码"}</button>
    <div className="auth-footer"><Link to="/login">返回登录</Link></div>
  </form></div>;
}

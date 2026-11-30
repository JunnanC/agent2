import type { FormEventHandler, ReactNode } from "react";
import { PlatformMark } from "./platform-mark";

type LoginFormProps = {
  portal: string;
  title: string;
  identifierId: string;
  identifierLabel: string;
  passwordId: string;
  identifier: string;
  password: string;
  onIdentifierChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onSubmit: FormEventHandler<HTMLFormElement>;
  submitting: boolean;
  error: string | null;
  footer?: ReactNode;
};

export function LoginForm(props: LoginFormProps) {
  return (
    <div className="auth-shell portal-login">
      <form className="auth-card" onSubmit={props.onSubmit} noValidate>
        <div className="auth-brand">
          <span className="brand-mark"><PlatformMark size={26} /></span>
          <span className="brand-name">实验教学平台</span>
          <span className="auth-portal">{props.portal}</span>
        </div>
        <h1>{props.title}</h1>
        <label className="form-label" htmlFor={props.identifierId}>{props.identifierLabel}</label>
        <input id={props.identifierId} className="field" autoComplete="username"
          value={props.identifier} onChange={(event) => props.onIdentifierChange(event.target.value)} />
        <label className="form-label" htmlFor={props.passwordId}>密码</label>
        <input id={props.passwordId} type="password" className="field" autoComplete="current-password"
          value={props.password} onChange={(event) => props.onPasswordChange(event.target.value)} />
        {props.error ? <div className="field-error" role="alert">{props.error}</div> : null}
        <button type="submit" className="btn primary" disabled={props.submitting}>
          {props.submitting ? "登录中…" : "登录"}
        </button>
        {props.footer ? <div className="auth-footer">{props.footer}</div> : null}
      </form>
    </div>
  );
}

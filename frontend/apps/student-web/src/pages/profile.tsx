import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { meApi, type Me } from "@edu/api-client";
import { Button, PageHeader, Panel, useToast } from "@edu/ui";
import { useSession } from "@/app/session";
import { NotificationPreferencesPanel } from "@/components/notification-preferences";

function ProfileForm({ me, reload }: { me: Me; reload: () => void }) {
  const toast = useToast();
  const [displayName, setDisplayName] = useState(me.display_name);
  const [studentNumber, setStudentNumber] = useState(me.student_number ?? "");
  const [boundNumber, setBoundNumber] = useState(me.student_number ?? "");
  const [errorMessage, setErrorMessage] = useState("");

  const save = useMutation({
    mutationFn: () => meApi.updateProfile({
      display_name: displayName.trim(),
      ...(!boundNumber && studentNumber.trim() ? { student_number: studentNumber.trim() } : {}),
    }, me.row_version),
    onSuccess: (saved) => {
      setErrorMessage("");
      setBoundNumber(saved.student_number ?? "");
      setStudentNumber(saved.student_number ?? "");
      toast.notify("个人资料已保存");
      reload();
    },
    onError: (error) => {
      const payload = (error as { payload?: { code?: string; message?: string } }).payload;
      setErrorMessage(payload?.code === "ROW_VERSION_CONFLICT"
        ? "资料已被其他设备更新，请刷新后重试。"
        : payload?.message ?? "保存失败，请稍后重试。");
    },
  });

  return <form onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
    <div style={{ display: "flex", gap: 12, alignItems: "center", marginBottom: 6 }}>
      <span className="avatar large">{(me.display_name ?? me.username ?? "").slice(0, 1)}</span>
      <div>
        <strong>{me.display_name || me.username}</strong>
        <small style={{ display: "block" }}>{me.username}</small>
      </div>
    </div>
    <label className="form-label" htmlFor="display-name">显示名称</label>
    <input id="display-name" className="field" required maxLength={64} disabled={save.isPending} value={displayName} onChange={(event) => setDisplayName(event.target.value)} />
    <label className="form-label" htmlFor="student-number">学号{boundNumber ? "（已绑定）" : ""}</label>
    <input id="student-number" className="field" value={studentNumber} readOnly={Boolean(boundNumber)}
      disabled={save.isPending} minLength={3} maxLength={32} pattern={"[A-Za-z0-9._\\-]{3,32}"}
      autoCapitalize="none" spellCheck={false} aria-describedby="student-number-help"
      onBlur={() => setStudentNumber(studentNumber.trim())}
      onChange={(event) => setStudentNumber(event.target.value)} />
    <p id="student-number-help" className="subtle">{boundNumber
      ? "教师可通过此学号导入你加入课程。仍可使用邮箱和密码登录，学号已固定。"
      : "绑定后，教师可直接用学号导入你加入课程，仍可使用邮箱登录。请核对本人学号，保存后不可自行修改。支持 3–32 位字母、数字、点、下划线或短横线。"}</p>
    <label className="form-label" htmlFor="email">邮箱</label>
    <input id="email" className="field" value={me.email} disabled />
    {errorMessage && <p className="field-error" role="alert">{errorMessage}</p>}
    <div className="section" style={{ marginTop: 12 }}>
      <Button type="submit" variant="primary" disabled={save.isPending || !displayName.trim()}>
        {save.isPending ? "保存中…" : "保存修改"}
      </Button>
    </div>
  </form>;
}

export function Profile() {
  const { me, loading, error, reload } = useSession();
  return (
    <>
      <PageHeader title="个人设置" />
      <div className="grid equal" style={{ alignItems: "start" }}>
        <Panel title={<h2>个人资料</h2>}>
          {loading ? <p role="status">正在加载个人资料…</p> : error || !me
            ? <p role="alert">无法加载个人资料。<Button onClick={reload}>重试</Button></p>
            : <ProfileForm key={`${me.public_id}:${me.row_version}`} me={me} reload={reload} />}
        </Panel>
        <NotificationPreferencesPanel />
      </div>
    </>
  );
}


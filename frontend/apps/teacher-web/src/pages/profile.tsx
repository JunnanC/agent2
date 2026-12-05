import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { meApi, type Me } from "@edu/api-client";
import { Button, PageHeader, Panel, useToast } from "@edu/ui";
import { useSession } from "@/app/session";
import { apiErrorMessage } from "@/lib/format";

function ProfileForm({ me, reload }: { me: Me; reload: () => void }) {
  const [name, setName] = useState(me.display_name);
  const [error, setError] = useState("");
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => meApi.updateProfile({ display_name: name.trim() }, me.row_version),
    onSuccess: () => { setError(""); toast.notify("个人资料已保存"); reload(); },
    onError: (reason) => setError(apiErrorMessage(reason)),
  });
  const status = me.teacher_qualification ?? "";
  return <form onSubmit={event => { event.preventDefault(); if (name.trim()) save.mutate(); }}>
    <label className="form-label" htmlFor="teacher-name">显示名称</label>
    <input id="teacher-name" className="field" required maxLength={64} disabled={save.isPending}
      value={name} onChange={e => setName(e.target.value)} />
    <label className="form-label" htmlFor="teacher-username">用户名</label>
    <input id="teacher-username" className="field" value={me.username} readOnly />
    <label className="form-label" htmlFor="teacher-email">邮箱</label>
    <input id="teacher-email" className="field" value={me.email} readOnly />
    <p className="subtle">教师资格：{({ ACTIVE: "已认证", PENDING: "待审核", REVOKED: "已撤销", REJECTED: "未通过" } as Record<string, string>)[status] || "未提供"}</p>
    {error && <p role="alert">{error}</p>}
    <Button type="submit" variant="primary" disabled={save.isPending || !name.trim()}>{save.isPending ? "保存中…" : "保存修改"}</Button>
  </form>;
}

export function Profile() {
  const { me, loading, error, reload } = useSession();
  return <><PageHeader title="个人设置" /><Panel className="teacher-profile" title={<h2>个人资料</h2>}>
    {loading ? <p role="status">正在加载个人资料…</p> : error || !me ? <p role="alert">无法加载个人资料。<Button onClick={reload}>重试</Button></p>
      : <ProfileForm key={`${me.public_id}:${me.row_version}`} me={me} reload={reload} />}
  </Panel></>;
}

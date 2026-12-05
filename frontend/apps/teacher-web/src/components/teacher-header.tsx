import { Link } from "react-router-dom";
import { NotificationBellIcon, PlatformMark } from "@edu/ui";

export function TeacherHeader({ name, unread = 0, onNotifications, onLogout }: {
  name: string; unread?: number; onNotifications: () => void; onLogout?: () => void;
}) {
  return <header className="top"><div className="wrap top-inner">
    <Link className="brand" to="/"><span className="brand-mark"><PlatformMark size={28} /></span>实验教学平台</Link>
    <div className="top-end">
      <button className="ui-notification-bell" type="button" aria-label={unread ? `通知中心，${unread} 条未读` : "通知中心"} title="通知中心" onClick={onNotifications}><NotificationBellIcon /></button>
      {onLogout ? <details className="profile-menu"><summary className="profile"><span className="avatar" aria-hidden="true">{name.slice(0, 1)}</span><span className="profile-name">{name}</span></summary>
        <div className="profile-menu-actions">
          <Link className="btn" to="/profile" onClick={event => event.currentTarget.closest("details")?.removeAttribute("open")}>个人设置</Link>
          <button className="btn" type="button" onClick={onLogout}>退出登录</button>
        </div>
      </details> : <span className="profile"><span className="avatar" aria-hidden="true">{name.slice(0, 1)}</span>{name}</span>}
    </div>
  </div></header>;
}

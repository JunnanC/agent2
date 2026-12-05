import { useId } from "react";
import type { AcademicCalendar } from "@edu/api-client";
import { defaultCalendar, endOfTeachingWeek, resolvedCalendar, calendarValid } from "@/lib/academic-calendar";

export function AcademicCalendarFields({ value, onChange, weekEnd = 16, disabled = false }: {
  value: AcademicCalendar; onChange: (value: AcademicCalendar) => void; weekEnd?: number; disabled?: boolean;
}) {
  const id = useId();
  const resolved = resolvedCalendar(value, weekEnd);
  const years = [...new Set([value.academic_year, ...Array.from({ length: 7 }, (_, i) => defaultCalendar().academic_year - 3 + i)])].sort((a, b) => b - a);
  return <fieldset className="academic-calendar-fields" disabled={disabled}>
    <legend>学期时间</legend>
    <div className="lab-fields">
      <label htmlFor={`${id}-year`}>课程学年<select id={`${id}-year`} className="field" value={value.academic_year}
        onChange={e => onChange({ ...value, academic_year: Number(e.target.value) })}>
        {years.map(year => <option key={year} value={year}>{year}–{year + 1} 学年</option>)}
      </select></label>
      <label htmlFor={`${id}-semester`}>学期<select id={`${id}-semester`} className="field" value={value.semester}
        onChange={e => onChange({ ...value, semester: e.target.value as AcademicCalendar["semester"] })}>
        {["第一学期", "第二学期", "短学期"].map(label => <option key={label}>{label}</option>)}
      </select></label>
      <label htmlFor={`${id}-start`}>学期开始日期<input id={`${id}-start`} className="field" type="date" required value={value.starts_on}
        onChange={e => onChange({ ...value, starts_on: e.target.value, ends_on: "" })} /></label>
      <label htmlFor={`${id}-end`}>学期结束日期<input id={`${id}-end`} className="field" type="date" required min={value.starts_on} value={resolved.ends_on}
        onChange={e => onChange({ ...value, ends_on: e.target.value })} /></label>
    </div>
    <p className="subtle">开始日期所在周为第 1 周，第 {weekEnd} 周结束于 {endOfTeachingWeek(value.starts_on, weekEnd) || "—"}。
      <button type="button" className="text-button" onClick={() => onChange({ ...value, ends_on: "" })}>按结束周推算</button>
    </p>
    {!calendarValid(resolved) && <p role="alert">请填写有效的起止日期，学期最长 60 周。</p>}
  </fieldset>;
}

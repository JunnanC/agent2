import { Fragment, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { TimetableSchedule, TimetableTerm } from "@edu/api-client";

import { occursOn, scheduleKey, shiftDate, shortDate, teachingWeek } from "@/lib/timetable-display";

const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const periodText = (start: number, end: number) => start === end ? String(start) : `${start}–${end}`;
const dayNumber = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000;
function courseKey(slot: TimetableSchedule) { return slot.course_id ?? `${slot.course_code}|${slot.course_title}`; }

export function StudentWeekTimetable({ slots, selected, term }: { slots: TimetableSchedule[]; selected: Date; term?: TimetableTerm }) {
  const monday = shiftDate(selected, -(selected.getDay() + 6) % 7);
  const week = teachingWeek(selected, term);
  const days = weekdays.slice(0, Math.max(5, ...slots.map(slot => slot.weekday))).map((name, index) => ({ name, date: shiftDate(monday, index) }));
  const sessions = slots.filter(slot => occursOn(slot, shiftDate(monday, slot.weekday - 1), term));
  const rows = [...new Map([...Array.from({ length: 5 }, (_, i) => ({ start: i * 2 + 1, end: i * 2 + 2 })),
    ...slots.map(slot => ({ start: slot.start_period, end: slot.end_period }))]
    .map(period => [periodText(period.start, period.end), period])).values()].sort((a, b) => a.start - b.start || a.end - b.end);
  const courses = [...new Map(slots.map(slot => [courseKey(slot), slot])).values()];
  const tone = (slot: TimetableSchedule) => ["blue", "teal", "slate"][courses.findIndex(course => courseKey(course) === courseKey(slot)) % 3];
  return <section className="student-week-table">
    <p className="agenda-week-summary">{shortDate(monday)} – {shortDate(shiftDate(monday, 6))} · {week == null ? `常规排课 · ${sessions.length} 个时段` : `第 ${week} 周 · 共 ${sessions.length} 次课`}</p>
    {/* Keyboard users can scroll the timetable without scrolling the entire page. */}
    {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
    <div className="student-week-scroll" role="region" aria-label="周课表" tabIndex={0}>
      <div className="student-week-grid" role="table" aria-label="学期周课表" style={{ "--week-days": days.length } as CSSProperties}>
        <div className="student-week-row" role="row">
          <div className="student-week-cell student-week-day student-week-period" role="columnheader">节次</div>
          {days.map(day => <div key={day.name} role="columnheader" className={`student-week-cell student-week-day${day.date.getDay() === selected.getDay() ? " is-selected" : ""}`}
            aria-current={dayNumber(day.date) === dayNumber(new Date()) ? "date" : undefined}>
            <strong>周{day.name}</strong><span>{shortDate(day.date)}</span>
          </div>)}
        </div>
        {rows.map(period => <div className="student-week-row" role="row" key={periodText(period.start, period.end)}>
          <div className="student-week-cell student-week-period" role="rowheader">{periodText(period.start, period.end)} 节</div>
          {days.map((day, index) => <div className={`student-week-cell${day.date.getDay() === selected.getDay() ? " is-selected-column" : ""}`} role="cell" key={day.name}>
            {sessions.filter(slot => slot.weekday === index + 1 && slot.start_period === period.start && slot.end_period === period.end).map(slot => {
              const conditions = week == null ? [slot.week_start != null && slot.week_end != null && `第 ${slot.week_start}–${slot.week_end} 周`,
                slot.week_parity === "ODD" ? "单周" : slot.week_parity === "EVEN" ? "双周" : ""].filter(Boolean).join(" · ") : "";
              const detail = [slot.classroom || "教室待定", conditions].filter(Boolean).join(" · ");
              const content = <Fragment><strong>{slot.course_title}</strong><span>{detail}</span></Fragment>;
              return slot.course_id ? <Link className="student-week-slot" data-tone={tone(slot)} key={scheduleKey(slot)} to={`/courses/${slot.course_id}`}
                aria-label={`${slot.course_title}，周${day.name}，第 ${periodText(period.start, period.end)} 节，${detail}`}>{content}</Link>
                : <div className="student-week-slot" data-tone={tone(slot)} key={scheduleKey(slot)}>{content}</div>;
            })}
          </div>)}
        </div>)}
      </div>
    </div>
    {sessions.length > 0 ? <div className="student-week-legend">{courses.filter(course => sessions.some(slot => courseKey(slot) === courseKey(course))).map(course =>
      <span key={courseKey(course)}><i data-tone={tone(course)} />{course.course_title}</span>)}</div>
      : <p className="agenda-empty">{slots.length ? "所选教学周没有排课。" : "本学期暂无排课。"}</p>}
  </section>;
}

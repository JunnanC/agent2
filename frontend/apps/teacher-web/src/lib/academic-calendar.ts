import type { AcademicCalendar, TimetableTerm } from "@edu/api-client";

export function defaultCalendar(term?: TimetableTerm): AcademicCalendar {
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());
  const year = Number(today.slice(0, 4));
  const month = Number(today.slice(5, 7));
  const start = term?.calendar?.starts_on || `${year}-${month >= 8 ? "09" : "03"}-01`;
  const namedYear = term?.name.match(/^(\d{4})[-–—]\d{4}/);
  return { academic_year: namedYear ? Number(namedYear[1]) : year - (month < 8 ? 1 : 0),
    semester: term?.name.includes("短学期") ? "短学期" : term?.name.includes("第二") || (!term?.calendar && month < 8) ? "第二学期" : "第一学期",
    starts_on: start, ends_on: term?.calendar?.ends_on || "" };
}

export function endOfTeachingWeek(start: string, week: number) {
  const date = new Date(`${start}T00:00:00Z`);
  if (!Number.isFinite(date.valueOf()) || !Number.isInteger(week) || week < 1 || week > 60) return "";
  date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7 + week * 7 - 1);
  return date.toISOString().slice(0, 10);
}

export function resolvedCalendar(calendar: AcademicCalendar, week: number): AcademicCalendar {
  return { ...calendar, ends_on: calendar.ends_on || endOfTeachingWeek(calendar.starts_on, week) };
}

export function calendarValid(calendar: AcademicCalendar) {
  return Boolean(calendar.starts_on && calendar.ends_on && calendar.ends_on >= calendar.starts_on &&
    (Date.parse(calendar.ends_on) - Date.parse(calendar.starts_on)) / 86_400_000 <= 420);
}

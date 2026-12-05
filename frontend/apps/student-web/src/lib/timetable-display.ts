import type { TimetableSchedule, TimetableTerm } from "@edu/api-client";

export const shortDate = (date: Date) => `${date.getMonth() + 1}/${date.getDate()}`;
export const shiftDate = (date: Date, days: number) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days, 12);
const mondayOf = (date: Date) => shiftDate(date, -(date.getDay() + 6) % 7);
const dayNumber = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000;

export function teachingWeek(date: Date, term?: TimetableTerm) {
  return term?.calendar ? Math.round((dayNumber(mondayOf(date)) - dayNumber(mondayOf(new Date(`${term.calendar.starts_on}T12:00:00`)))) / 7) + 1 : undefined;
}

export function occursOn(slot: TimetableSchedule, date: Date, term?: TimetableTerm) {
  const week = teachingWeek(date, term);
  const calendar = term?.calendar;
  const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  return (!calendar || (key >= calendar.starts_on && key <= calendar.ends_on)) &&
    (!slot.starts_on || key >= slot.starts_on) && (!slot.ends_on || key <= slot.ends_on) &&
    (week == null || ((slot.week_start == null || week >= slot.week_start) &&
      (slot.week_end == null || week <= slot.week_end) &&
      (slot.week_parity === "ALL" || slot.week_parity === (week % 2 === 0 ? "EVEN" : "ODD"))));
}

export function scheduleKey(slot: TimetableSchedule) {
  return [slot.course_id, slot.course_code, slot.course_title, slot.weekday, slot.start_period, slot.end_period,
    slot.week_start, slot.week_end, slot.week_parity, slot.classroom].join("|");
}

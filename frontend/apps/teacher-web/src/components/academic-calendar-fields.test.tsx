import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { AcademicCalendarFields } from "./academic-calendar-fields";
import { endOfTeachingWeek } from "@/lib/academic-calendar";

afterEach(cleanup);
it("derives the last Sunday from week one, including year boundaries", () => {
  expect(endOfTeachingWeek("2026-09-09", 16)).toBe("2026-12-27");
  expect(endOfTeachingWeek("2026-12-30", 2)).toBe("2027-01-10");
  expect(endOfTeachingWeek("", 16)).toBe("");
});
it("updates derived dates while allowing a teacher to choose an earlier semester end", () => {
  function Form() {
    const [value, setValue] = useState({ academic_year: 2026, semester: "第一学期" as const, starts_on: "2026-09-07", ends_on: "" });
    const [week, setWeek] = useState(16);
    return <><AcademicCalendarFields value={value} onChange={v => setValue({ ...v, semester: "第一学期" })} weekEnd={week} />
      <button onClick={() => setWeek(8)}>改为八周</button></>;
  }
  render(<Form />);
  expect(screen.getByLabelText("学期结束日期")).toHaveValue("2026-12-27");
  fireEvent.click(screen.getByText("改为八周"));
  expect(screen.getByLabelText("学期结束日期")).toHaveValue("2026-11-01");
  fireEvent.change(screen.getByLabelText("学期结束日期"), { target: { value: "2026-10-30" } });
  expect(screen.getByLabelText("学期结束日期")).toHaveValue("2026-10-30");
});

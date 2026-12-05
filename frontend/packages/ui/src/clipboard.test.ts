import { afterEach, expect, it, vi } from "vitest";
import { copyText } from "./clipboard";

afterEach(() => {
  vi.restoreAllMocks(); vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "execCommand");
  window.getSelection()?.removeAllRanges();
  document.body.replaceChildren();
});

function legacyCopy(implementation: () => boolean) {
  vi.stubGlobal("navigator", {});
  const exec = vi.fn(implementation);
  Object.defineProperty(document, "execCommand", { configurable: true, value: exec });
  return exec;
}

it("uses the modern clipboard API when it succeeds", async () => {
  const writeText = vi.fn(async () => {});
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  expect(await copyText("完整课程码")).toBe(true);
  expect(writeText).toHaveBeenCalledExactlyOnceWith("完整课程码");
  expect(document.querySelector("textarea")).toBeNull();
});

it("selects the entire value inside the active native dialog and restores focus", async () => {
  const dialog = document.createElement("dialog");
  dialog.open = true;
  const button = document.createElement("button");
  dialog.append(button); document.body.append(dialog); button.focus();
  const value = "0123456789abcdef:激活码_ABCDEFGHIJKLMNOPQRSTUVWXYZ\n第二行";
  const exec = legacyCopy(() => {
    const selected = document.activeElement as HTMLTextAreaElement;
    expect(selected.parentElement).toBe(dialog);
    expect(selected.value.slice(selected.selectionStart, selected.selectionEnd)).toBe(value);
    return true;
  });
  expect(await copyText(value)).toBe(true);
  expect(exec).toHaveBeenCalledWith("copy");
  expect(document.activeElement).toBe(button);
  expect(document.querySelector("textarea")).toBeNull();
});

it("supports ARIA dialogs and restores the original input selection", async () => {
  const dialog = document.createElement("div");
  dialog.setAttribute("role", "dialog");
  const field = document.createElement("input");
  field.value = "selected-before-copy";
  dialog.append(field); document.body.append(dialog); field.focus();
  field.setSelectionRange(2, 8, "backward");
  legacyCopy(() => {
    expect(document.activeElement?.parentElement).toBe(dialog);
    return true;
  });
  expect(await copyText("invite-123")).toBe(true);
  expect(document.activeElement).toBe(field);
  expect([field.selectionStart, field.selectionEnd, field.selectionDirection]).toEqual([2, 8, "backward"]);
});

it("copies in a nested activation dialog inside the top layer on HTTP", async () => {
  const native = document.createElement("dialog"); native.open = true;
  const nested = document.createElement("div"); nested.setAttribute("role", "dialog");
  const button = document.createElement("button"); nested.append(button); native.append(nested);
  document.body.append(native); button.focus();
  legacyCopy(() => {
    const helper = document.activeElement as HTMLTextAreaElement;
    expect(helper.parentElement).toBe(nested);
    expect(helper.value.slice(helper.selectionStart, helper.selectionEnd)).toBe("ACT-2026-完整激活码");
    return true;
  });
  expect(await copyText("ACT-2026-完整激活码")).toBe(true);
  expect(document.activeElement).toBe(button);
});

it("uses the last open dialog when no control inside one has focus", async () => {
  const first = document.createElement("dialog");
  const last = document.createElement("dialog");
  first.open = last.open = true;
  document.body.append(first, last);
  legacyCopy(() => {
    expect(document.activeElement?.parentElement).toBe(last);
    return true;
  });
  expect(await copyText("invite-123")).toBe(true);
});

it("falls back if the asynchronous clipboard API is denied", async () => {
  const exec = legacyCopy(() => true);
  vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn(async () => { throw new Error("denied"); }) } });
  expect(await copyText("invite-123")).toBe(true);
  expect(exec).toHaveBeenCalledWith("copy");
});

it("reports failure and removes the helper when selection copying is refused", async () => {
  legacyCopy(() => false);
  expect(await copyText("invite-123")).toBe(false);
  expect(document.querySelector("textarea")).toBeNull();
});

it("does not claim success if the temporary selection cannot receive focus", async () => {
  const exec = legacyCopy(() => true);
  vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(() => {});
  expect(await copyText("invite-123")).toBe(false);
  expect(exec).not.toHaveBeenCalled();
  expect(document.querySelector("textarea")).toBeNull();
});

it("restores the document's original text selection", async () => {
  document.body.innerHTML = "<p>original selected text</p>";
  const range = document.createRange();
  range.selectNodeContents(document.querySelector("p")!);
  window.getSelection()!.removeAllRanges();
  window.getSelection()!.addRange(range);
  legacyCopy(() => true);
  expect(await copyText("invite-123")).toBe(true);
  expect(window.getSelection()!.toString()).toBe("original selected text");
});

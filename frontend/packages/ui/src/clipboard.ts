function copySelectedText(text: string): boolean {
  const active = document.activeElement;
  const selection = window.getSelection();
  const ranges = selection ? Array.from({ length: selection.rangeCount }, (_, index) =>
    selection.getRangeAt(index).cloneRange()) : [];
  const field = active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement ? active : null;
  const start = field?.selectionStart;
  const end = field?.selectionEnd;
  const direction = field?.selectionDirection;
  // showModal() makes nodes outside the native dialog inert, including copy helpers.
  const host = active?.closest('dialog[open], [role="dialog"], [role="alertdialog"]') ??
    Array.from(document.querySelectorAll("dialog[open]")).at(-1) ?? document.body;
  const input = document.createElement("textarea");
  input.value = text;
  input.readOnly = true;
  input.tabIndex = -1;
  input.setAttribute("aria-hidden", "true");
  Object.assign(input.style, { position: "fixed", top: "0", left: "0", width: "1px", height: "1px", opacity: "0" });
  try {
    host.append(input);
    input.focus({ preventScroll: true });
    input.select();
    input.setSelectionRange(0, text.length);
    if (document.activeElement !== input || input.selectionEnd !== text.length) return false;
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    input.remove();
    if (active instanceof HTMLElement && active.isConnected) active.focus({ preventScroll: true });
    if (field?.isConnected && start != null && end != null) {
      field.setSelectionRange(start, end, direction ?? undefined);
    } else if (selection) {
      selection.removeAllRanges();
      for (const range of ranges) selection.addRange(range);
    }
  }
}

export async function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // HTTP and browsers denying the async API can still allow copying a selection.
    }
  }
  return copySelectedText(text);
}

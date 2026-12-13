export function formatChoiceOptionLetters(options: ReadonlyArray<{ id: string }>, selectedIds: readonly string[]): string {
  return options.flatMap((option, index) => selectedIds.includes(option.id)
    ? [String.fromCharCode(65 + index)] : []).join("、");
}

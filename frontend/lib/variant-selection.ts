export function visibleVariant<T extends { id: string }>(
  rows: readonly T[],
  selectedId: string | null,
): T | undefined {
  return rows.find((row) => row.id === selectedId) ?? rows[0];
}

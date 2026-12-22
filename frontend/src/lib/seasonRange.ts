// Rango de fechas de una temporada: de 60 días antes a 40 después de Thanksgiving (cuarto jueves de noviembre), como el
// simulador. Lo usan las pantallas de historial de ventas (Picos de ventas, Precio z y óptimo).

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

export function seasonRange(year: number): { start: string; end: string } {
  const first = new Date(year, 10, 1)
  const thanksgiving = new Date(year, 10, 1 + ((4 - first.getDay() + 7) % 7) + 21)
  const add = (n: number) => iso(new Date(thanksgiving.getFullYear(), thanksgiving.getMonth(), thanksgiving.getDate() + n))
  return { start: add(-60), end: add(40) }
}

/** El año actual y los dos anteriores, para los atajos de temporada. */
export const seasonYears = (): number[] => {
  const y = new Date().getFullYear()
  return [y, y - 1, y - 2]
}

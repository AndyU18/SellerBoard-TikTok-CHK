// Desglose por canal de la suma de canales del simulador. Importado por pages/InventorySimulator.
// Datos: SimulationResponse.by_channel y curve_by_channel (backend: app/inventory_simulator_channels.py).
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { axisNumber, ChartCard, EmptyChart } from '@/components/charts/kit'
import { count, money } from '@/lib/format'
import type { SimulationResponse } from '@/lib/inventorySimulator'
import { t } from '@/i18n'

export const channelLabel = (c: string) => ({ amazon: 'Amazon', tiktok_shop: 'TikTok Shop', walmart: 'Walmart' })[c] ?? c

const COLORS = ['#2563eb', '#ec4899', '#f59e0b', '#10b981', '#8b5cf6']
const pct0 = (v: number) => `${(v * 100).toFixed(0)} %`
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

export function ChannelBreakdown({ data }: { data: SimulationResponse }) {
  const rows = data.by_channel ?? []
  if (!rows.length) return null
  const names = rows.map((x) => x.channel)
  const curve = (data.curve_by_channel ?? []).map((p) => ({ date: p.date, ...p.values }))
  return (
    <>
      <Card>
        <CardContent className="space-y-3 pt-6">
          <div>
            <h2 className="text-lg font-semibold">{t('Por canal')}</h2>
            <p className="text-muted-foreground text-xs">
              {t('Cada canal se calibra y se simula aparte; el inventario es un solo lote que se vende con la demanda de todos juntos.')}
            </p>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead className="text-right">{t('Demanda esperada')}</TableHead>
                <TableHead className="text-right">{t('Parte del total')}</TableHead>
                <TableHead className="text-right">{t('Rango (10 % – 90 %)')}</TableHead>
                <TableHead className="text-right">{t('Precio')}</TableHead>
                <TableHead className="text-right">{t('Anuncios')}</TableHead>
                <TableHead>{t('Forma de temporada')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((x) => (
                <TableRow key={x.channel}>
                  <TableCell className="font-medium">{channelLabel(x.channel)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(x.expected_demand))}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(x.share)}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {count(Math.round(x.demand_p10))} – {count(Math.round(x.demand_p90))}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{money(x.price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(x.ads_budget)}</TableCell>
                  <TableCell>{x.shape_source === 'own' ? t('Propia') : t('De toda la marca')}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <ChartCard
        title={t('Demanda acumulada por canal')}
        subtitle={t('Caso típico (50 %) de lo que pediría cada canal si hubiera inventario de sobra.')}
        csv={curve.map((p) => ({ ...p }))}
        filename="simulacion-inventario-canales"
      >
        {curve.length === 0 ? (
          <EmptyChart />
        ) : (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={curve} margin={{ top: 12, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="date" tickFormatter={shortDay} tick={{ fontSize: 11 }} minTickGap={36} />
              <YAxis tickFormatter={axisNumber} tick={{ fontSize: 11 }} width={52} />
              <Tooltip labelFormatter={(l) => shortDay(String(l))} formatter={(v, n) => [count(Math.round(Number(v))), channelLabel(String(n))]} />
              <Legend formatter={(n) => channelLabel(String(n))} />
              {names.map((c, i) => (
                <Line key={c} type="monotone" dataKey={c} stroke={COLORS[i % COLORS.length]} dot={false} strokeWidth={2} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        )}
      </ChartCard>
    </>
  )
}

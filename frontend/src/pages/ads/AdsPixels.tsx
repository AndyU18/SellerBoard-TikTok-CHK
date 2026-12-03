import { useState } from 'react'

import { ConfirmDialog, DataTable, Problems, ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { SELECT, TD, TH } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

/** Píxeles, conversiones personalizadas y envío de eventos de PRUEBA con la Events API. */
export function AdsPixels({ ctx }: { ctx: AdsContext }) {
  const data = useAsync(() => tiktokAds.pixels(ctx.advertiserId), [ctx.advertiserId])
  const pixels = data.data?.pixels ?? []
  const [form, setForm] = useState({
    pixelCode: '',
    testCode: '',
    event: 'CompletePayment',
    value: '',
    currency: 'USD',
    email: '',
    phone: '',
    pageUrl: '',
  })
  const [confirm, setConfirm] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const pixelCode = form.pixelCode || pixels.find((p) => p.code)?.code || ''
  const urlOk = form.pageUrl === '' || /^https?:\/\/\S+$/.test(form.pageUrl)
  const valueOk = form.value === '' || Number(form.value) >= 0
  const ready = ctx.canWrite && pixelCode !== '' && /^[A-Za-z0-9_.-]+$/.test(form.testCode) && urlOk && valueOk

  async function send() {
    const out = await tiktokAds.sendTestEvent(ctx.advertiserId, {
      pixel_code: pixelCode,
      test_event_code: form.testCode.trim(),
      event: form.event,
      value: form.value === '' ? null : Number(form.value),
      currency: form.value === '' ? null : form.currency.trim() || null,
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      page_url: form.pageUrl.trim() || null,
    })
    setNotice(out.note)
    setForm({ ...form, email: '', phone: '' })
  }

  return (
    <div className="space-y-4">
      <ReadOnlyNote canManage={ctx.status.can_manage} readOnly={ctx.status.read_only} />
      <ErrorAlert message={data.error} />
      <Problems list={data.data?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Píxeles ({{length}})', { length: pixels.length })}</CardTitle>
        </CardHeader>
        <CardContent>
          {pixels.length === 0 && !data.loading ? (
            <Callout tone="info">
              {t('Esta cuenta no tiene píxeles. Créalo en TikTok Ads Manager → Events (el pixel de TikTok Shop se conecta desde Seller Center) y aparecerá aquí.')}
            </Callout>
          ) : (
            <DataTable
              head={
                <>
                  <th className={TH}>{t('Píxel')}</th>
                  <th className={TH}>{t('Código')}</th>
                  <th className={TH}>{t('Estado')}</th>
                  <th className={TH}>{t('Eventos configurados')}</th>
                  <th className={TH}>{t('Creado')}</th>
                </>
              }
            >
              {pixels.map((p) => (
                <tr key={p.id} className="border-t">
                  <td className={TD}>
                    <div className="font-medium">{p.name ?? p.id}</div>
                    <div className="text-muted-foreground font-mono text-[10px]">{p.id}</div>
                  </td>
                  <td className={`${TD} font-mono`}>{p.code ?? '—'}</td>
                  <td className={TD}>
                    <Pill label={p.status ?? '—'} className={p.status && /ACTIVE|ENABLE|NORMAL/i.test(p.status) ? PILL.green : PILL.slate} />
                  </td>
                  <td className={TD}>{p.events.length ? p.events.join(', ') : '—'}</td>
                  <td className={TD}>{p.created_at?.slice(0, 10) ?? '—'}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Conversiones personalizadas ({{v}})', { v: data.data?.custom_conversions.length ?? 0 })}</CardTitle>
        </CardHeader>
        <CardContent>
          {(data.data?.custom_conversions ?? []).length === 0 ? (
            <p className="text-muted-foreground text-sm">{t('Sin conversiones personalizadas asociadas a los píxeles.')}</p>
          ) : (
            <ul className="divide-y rounded-md border text-sm">
              {data.data?.custom_conversions.map((c, i) => (
                <li key={i} className="p-2">
                  {String(c.name ?? c.custom_conversion_name ?? c.custom_conversion_id ?? t('Conversión {{v}}', { v: i + 1 }))}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Events API: enviar un evento de prueba')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {notice && <Callout tone="info">{notice}</Callout>}
          <Callout tone="info">
            {t('Solo se envían eventos de prueba: necesitas el «código de evento de prueba» de Events Manager → Probar eventos, y el evento aparece ahí sin tocar tus conversiones reales. El correo y el teléfono se convierten a SHA-256 en el servidor y no se guardan.')}
          </Callout>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Píxel')}</span>
              <select className={SELECT} value={pixelCode} onChange={(e) => setForm({ ...form, pixelCode: e.target.value })}>
                {pixels
                  .filter((p) => p.code)
                  .map((p) => (
                    <option key={p.id} value={p.code ?? ''}>
                      {p.name ?? p.id} ({p.code})
                    </option>
                  ))}
                {pixels.length === 0 && <option value="">{t('Sin píxeles')}</option>}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Código de prueba')}</span>
              <Input className="w-40" value={form.testCode} onChange={(e) => setForm({ ...form, testCode: e.target.value })} placeholder={t('TEST12345')} autoComplete="off" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Evento')}</span>
              <select className={SELECT} value={form.event} onChange={(e) => setForm({ ...form, event: e.target.value })}>
                {ctx.status.events.map((ev) => (
                  <option key={ev} value={ev}>
                    {ev}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Valor')}</span>
              <Input className="w-28" type="number" min={0} step="0.01" value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Moneda')}</span>
              <Input className="w-20" maxLength={3} value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} />
            </label>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Correo del cliente (opcional)')}</span>
              <Input className="w-64" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="off" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Teléfono (opcional)')}</span>
              <Input className="w-44" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} autoComplete="off" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('URL de la página (opcional)')}</span>
              <Input className="w-72" value={form.pageUrl} onChange={(e) => setForm({ ...form, pageUrl: e.target.value })} aria-invalid={!urlOk} />
            </label>
            <Button type="button" disabled={!ready} onClick={() => setConfirm(true)}>
              {t('Revisar y enviar')}
            </Button>
          </div>
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirm}
        title={t('Enviar evento de prueba')}
        lines={[
          { label: t('Píxel'), value: pixelCode },
          { label: t('Código de prueba'), value: form.testCode.trim() },
          { label: t('Evento'), value: form.event },
          { label: t('Valor'), value: form.value === '' ? '—' : `${form.value} ${form.currency}` },
          { label: t('Datos del cliente'), value: form.email || form.phone ? t('Sí (se envían en SHA-256)') : 'No' },
        ]}
        confirmLabel={t('Enviar evento de prueba')}
        onConfirm={send}
        onClose={() => setConfirm(false)}
      />
    </div>
  )
}

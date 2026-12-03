import { useState } from 'react'

import { ConfirmDialog, DataTable, Problems, ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { SELECT, TD, TH, formatInt } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const KIND_LABEL: Record<string, string> = { EMAIL_SHA256: t('Correos electrónicos'), PHONE_SHA256: t('Teléfonos') }

/** Audiencias de clientes y guardadas. Crear una audiencia desde una lista de clientes (se hashea en el servidor). */
export function AdsAudiences({ ctx }: { ctx: AdsContext }) {
  const [reload, setReload] = useState(0)
  const data = useAsync(() => tiktokAds.audiences(ctx.advertiserId), [ctx.advertiserId, reload])
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [form, setForm] = useState({ name: '', kind: 'EMAIL_SHA256', text: '', hashed: false })
  const [confirm, setConfirm] = useState<'create' | 'delete' | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const identifiers = form.text
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  const canCreate = ctx.canWrite && form.name.trim() !== '' && identifiers.length > 0
  const custom = data.data?.custom ?? []
  const chosen = custom.filter((a) => selected.has(a.id))

  async function create() {
    const out = await tiktokAds.createAudience(ctx.advertiserId, {
      name: form.name.trim(),
      kind: form.kind,
      identifiers,
      hashed: form.hashed,
    })
    setForm({ name: '', kind: form.kind, text: '', hashed: false })
    setNotice(
      t('Audiencia enviada a TikTok: {{submitted}} identificadores válidos{{v}}. ', { submitted: out.submitted, v: out.rejected ? t(', {{rejected}} descartados por formato', { rejected: out.rejected }) : '' }) +
        t('TikTok tarda un rato en procesarla y necesita un mínimo de coincidencias para poder usarla.'),
    )
    setReload((n) => n + 1)
  }

  async function remove() {
    const ids = chosen.map((a) => a.id)
    await tiktokAds.deleteAudiences(ctx.advertiserId, ids)
    setSelected(new Set())
    setNotice(`${ids.length} audiencia(s) borrada(s).`)
    setReload((n) => n + 1)
  }

  return (
    <div className="space-y-4">
      <ReadOnlyNote canManage={ctx.status.can_manage} readOnly={ctx.status.read_only} />
      {notice && <Callout tone="info">{notice}</Callout>}
      <ErrorAlert message={data.error} />
      <Problems list={data.data?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">{t('Audiencias de clientes ({{length}})', { length: custom.length })}</CardTitle>
          <Button type="button" variant="outline" size="sm" disabled={!ctx.canWrite || chosen.length === 0} onClick={() => setConfirm('delete')}>{t('Borrar seleccionadas ({{length}})', { length: chosen.length })}</Button>
        </CardHeader>
        <CardContent>
          {custom.length === 0 && !data.loading ? (
            <p className="text-muted-foreground text-sm">{t('Esta cuenta no tiene audiencias de clientes. Crea una abajo con tu lista de clientes.')}</p>
          ) : (
            <DataTable
              head={
                <>
                  <th className={TH}>
                    <span className="sr-only">{t('Elegir')}</span>
                  </th>
                  <th className={TH}>{t('Nombre')}</th>
                  <th className={TH}>{t('Tipo')}</th>
                  <th className={`${TH} text-right`}>{t('Tamaño')}</th>
                  <th className={TH}>{t('Estado')}</th>
                  <th className={TH}>{t('Creada')}</th>
                  <th className={TH}>{t('Vence')}</th>
                </>
              }
            >
              {custom.map((a) => (
                <tr key={a.id} className="border-t">
                  <td className={TD}>
                    <input
                      type="checkbox"
                      aria-label={t('Elegir {{v}}', { v: a.name ?? a.id })}
                      checked={selected.has(a.id)}
                      onChange={(e) => {
                        const next = new Set(selected)
                        if (e.target.checked) next.add(a.id)
                        else next.delete(a.id)
                        setSelected(next)
                      }}
                    />
                  </td>
                  <td className={TD}>
                    <div className="font-medium">{a.name ?? '—'}</div>
                    <div className="text-muted-foreground font-mono text-[10px]">{a.id}</div>
                  </td>
                  <td className={TD}>{a.type ?? '—'}</td>
                  <td className={`${TD} text-right tabular-nums`}>{formatInt(a.size)}</td>
                  <td className={TD}>
                    {a.valid === false ? (
                      <Pill label={t('No válida')} className={PILL.red} />
                    ) : a.expiring ? (
                      <Pill label={t('Por vencer')} className={PILL.amber} />
                    ) : (
                      <Pill label={t('Válida')} className={PILL.green} />
                    )}
                    {a.shared && <span className="text-muted-foreground ml-2 text-[10px]">{t('compartida')}</span>}
                  </td>
                  <td className={TD}>{a.created_at?.slice(0, 10) ?? '—'}</td>
                  <td className={TD}>{a.expires_at?.slice(0, 10) ?? '—'}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Audiencias guardadas ({{v}})', { v: data.data?.saved.length ?? 0 })}</CardTitle>
        </CardHeader>
        <CardContent>
          {(data.data?.saved ?? []).length === 0 ? (
            <p className="text-muted-foreground text-sm">{t('Sin audiencias guardadas (segmentaciones por intereses, edad, etc.).')}</p>
          ) : (
            <ul className="divide-y rounded-md border text-sm">
              {data.data?.saved.map((s) => (
                <li key={s.id} className="p-2">
                  <div className="font-medium">{s.name ?? s.id}</div>
                  <div className="text-muted-foreground text-xs">{t('Segmentación: {{v}}', { v: s.targeting.length ? s.targeting.join(', ') : t('sin criterios') })}</div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Crear audiencia desde una lista de clientes')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Callout tone="info">
            {t('Pega correos o teléfonos (uno por línea). El servidor los normaliza y los convierte a SHA-256 antes de enviarlos; nunca se guardan ni quedan en la bitácora. Úsala para prospección, retargeting o exclusiones.')}
          </Callout>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Nombre')}</span>
              <Input className="w-64" maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Qué contiene la lista')}</span>
              <select className={SELECT} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                {ctx.status.audience_kinds.map((k) => (
                  <option key={k} value={k}>
                    {KIND_LABEL[k] ?? k}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.hashed} onChange={(e) => setForm({ ...form, hashed: e.target.checked })} />
              {t('Ya vienen en SHA-256')}
            </label>
          </div>
          <textarea
            value={form.text}
            onChange={(e) => setForm({ ...form, text: e.target.value })}
            rows={6}
            spellCheck={false}
            autoComplete="off"
            aria-label={t('Lista de clientes')}
            placeholder={form.kind === 'EMAIL_SHA256' ? 'cliente1@correo.com\ncliente2@correo.com' : '+1 555 010 9999\n555-010-8888'}
            className="bg-background w-full rounded-md border p-2 font-mono text-xs"
          />
          <div className="flex items-center gap-3">
            <Button type="button" disabled={!canCreate} onClick={() => setConfirm('create')}>
              {t('Revisar y crear')}
            </Button>
            <span className="text-muted-foreground text-xs">{t('{{toLocaleString}} identificadores', { toLocaleString: identifiers.length.toLocaleString('en-US') })}</span>
          </div>
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirm === 'create'}
        title={t('Crear audiencia de clientes')}
        lines={[
          { label: t('Nombre'), value: form.name.trim() },
          { label: t('Tipo'), value: KIND_LABEL[form.kind] ?? form.kind },
          { label: t('Identificadores a enviar'), value: identifiers.length.toLocaleString('en-US') },
          { label: t('Formato'), value: form.hashed ? t('Ya en SHA-256') : t('Se convierten a SHA-256 en el servidor') },
        ]}
        onConfirm={create}
        onClose={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === 'delete'}
        title={t('Borrar audiencias')}
        danger
        confirmLabel={t('Borrar en TikTok')}
        lines={[{ label: t('Audiencias'), value: chosen.map((a) => a.name ?? a.id).join(', ') }]}
        note={t('Borrar una audiencia es irreversible y deja sin público a los grupos de anuncios que la usan.')}
        onConfirm={remove}
        onClose={() => setConfirm(null)}
      />
    </div>
  )
}

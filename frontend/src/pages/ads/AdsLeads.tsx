import { useState } from 'react'

import { ConfirmDialog, DataTable, Problems, ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { TD, TH } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext, type LeadForm } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

/** Formularios de leads y descarga de los leads (CSV) para llevarlos a tu CRM. */
export function AdsLeads({ ctx }: { ctx: AdsContext }) {
  const data = useAsync(() => tiktokAds.leadForms(ctx.advertiserId), [ctx.advertiserId])
  const [target, setTarget] = useState<LeadForm | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const forms = data.data?.forms ?? []

  async function download() {
    if (!target) return
    const out = await tiktokAds.downloadLeads(ctx.advertiserId, target.id)
    setNotice(`Descargado ${out.filename}: ${out.count} lead(s).`)
  }

  return (
    <div className="space-y-4">
      <ReadOnlyNote canManage={ctx.status.can_manage} readOnly={ctx.status.read_only} />
      <Callout tone="info">
        {t('Los leads contienen datos de personas (nombre, correo, teléfono). La app los descarga directo a tu equipo en un CSV y no los guarda: en la bitácora solo queda de qué formulario se descargaron. Para llevarlos a tu CRM, importa ese CSV.')}
      </Callout>
      {notice && <Callout tone="info">{notice}</Callout>}
      <ErrorAlert message={data.error} />
      <Problems list={data.data?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Formularios ({{length}})', { length: forms.length })}</CardTitle>
        </CardHeader>
        <CardContent>
          {forms.length === 0 && !data.loading ? (
            <p className="text-muted-foreground text-sm">
              {t('Esta cuenta no tiene formularios de leads. Se crean en TikTok Ads Manager (Instant Form) para campañas con objetivo «Generación de leads».')}
            </p>
          ) : (
            <DataTable
              head={
                <>
                  <th className={TH}>{t('Formulario')}</th>
                  <th className={TH}>{t('Estado')}</th>
                  <th className={TH}>{t('Tipo')}</th>
                  <th className={TH}>{t('Creado')}</th>
                  <th className={TH}>
                    <span className="sr-only">{t('Acciones')}</span>
                  </th>
                </>
              }
            >
              {forms.map((f) => (
                <tr key={f.id} className="border-t">
                  <td className={TD}>
                    <div className="font-medium">{f.name ?? f.id}</div>
                    <div className="text-muted-foreground font-mono text-[10px]">{f.id}</div>
                  </td>
                  <td className={TD}>{f.status ?? '—'}</td>
                  <td className={TD}>{f.type ?? '—'}</td>
                  <td className={TD}>{f.created_at?.slice(0, 10) ?? '—'}</td>
                  <td className={`${TD} text-right`}>
                    <Button type="button" size="sm" variant="outline" disabled={!ctx.canWrite} onClick={() => setTarget(f)}>
                      {t('Descargar leads (CSV)')}
                    </Button>
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={target !== null}
        title={t('Descargar leads')}
        lines={[
          { label: t('Formulario'), value: target?.name ?? target?.id ?? '' },
          { label: t('Contenido'), value: t('Datos de personas (nombre, correo, teléfono…)') },
        ]}
        note={t('Se pide a TikTok que prepare la descarga (puede tardar unos segundos) y el CSV se guarda en tu equipo.')}
        confirmLabel={t('Pedir y descargar CSV')}
        onConfirm={download}
        onClose={() => setTarget(null)}
      />
    </div>
  )
}

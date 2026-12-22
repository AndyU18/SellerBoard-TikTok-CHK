import { useState } from 'react'

import { ConfirmDialog, DataTable, FatiguePill, Problems, ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert, Kpi } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { CHIP, SELECT, TD, TH, formatInt, formatMetric, formatMoney } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Sub = 'library' | 'fatigue' | 'upload'
const SUBS: { id: Sub; label: string }[] = [
  { id: 'library', label: t('Biblioteca') },
  { id: 'fatigue', label: t('Rendimiento y fatiga') },
  { id: 'upload', label: t('Subir') },
]
const ACTIVE = 'bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900'
const PAGE = 24
const MB = 1024 * 1024

const bytes = (n: number | null) => (n == null ? '—' : n >= MB ? `${(n / MB).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`)

/** Creativos: biblioteca (Asset Library), análisis de fatiga por anuncio y subida de videos e imágenes. */
export function AdsCreatives({ ctx }: { ctx: AdsContext }) {
  const [sub, setSub] = useState<Sub>('library')
  return (
    <div className="space-y-4">
      <div className="flex gap-1" role="tablist" aria-label={t('Creativos')}>
        {SUBS.map((s) => (
          <button key={s.id} type="button" role="tab" aria-selected={sub === s.id} className={`${CHIP} ${sub === s.id ? ACTIVE : ''}`} onClick={() => setSub(s.id)}>
            {t(s.label)}
          </button>
        ))}
      </div>
      {sub === 'library' && <Library ctx={ctx} />}
      {sub === 'fatigue' && <Fatigue ctx={ctx} />}
      {sub === 'upload' && <Upload ctx={ctx} />}
    </div>
  )
}

function Library({ ctx }: { ctx: AdsContext }) {
  const data = useAsync(() => tiktokAds.library(ctx.advertiserId), [ctx.advertiserId])
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const d = data.data
  const q = search.trim().toLowerCase()
  const videos = (d?.videos ?? []).filter((v) => !q || `${v.name ?? ''} ${v.id}`.toLowerCase().includes(q))
  const shown = videos.slice(page * PAGE, page * PAGE + PAGE)

  return (
    <div className="space-y-4">
      <ErrorAlert message={data.error} />
      <Problems list={d?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Kpi title={t('Videos')} value={formatInt(d.videos.length)} />
            <Kpi title={t('Imágenes')} value={formatInt(d.images.length)} />
            <Kpi title={t('Portfolios creativos')} value={formatInt(d.portfolios.length)} />
          </div>
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">{t('Videos ({{length}})', { length: videos.length })}</CardTitle>
              <Input
                className="w-56"
                placeholder={t('Buscar por nombre o ID')}
                aria-label={t('Buscar videos')}
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(0)
                }}
              />
            </CardHeader>
            <CardContent className="space-y-3">
              {videos.length === 0 ? (
                <p className="text-muted-foreground text-sm">{t('No hay videos en la biblioteca de esta cuenta.')}</p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
                  {shown.map((v) => (
                    <figure key={v.id} className="overflow-hidden rounded-md border text-xs">
                      {v.preview_url ? (
                        <img src={v.preview_url} alt={v.name ?? v.id} loading="lazy" className="aspect-[9/16] w-full bg-slate-100 dark:bg-slate-800 object-cover" />
                      ) : (
                        <div className="text-muted-foreground flex aspect-[9/16] w-full items-center justify-center bg-slate-100 dark:bg-slate-800">{t('Sin vista previa')}</div>
                      )}
                      <figcaption className="space-y-0.5 p-2">
                        <div className="truncate font-medium" title={v.name ?? v.id}>
                          {v.name ?? v.id}
                        </div>
                        <div className="text-muted-foreground">
                          {v.duration != null ? `${v.duration.toFixed(0)} s` : '—'} · {v.width && v.height ? `${v.width}×${v.height}` : '—'} · {bytes(v.size)}
                        </div>
                        <div className="text-muted-foreground font-mono text-[10px]">{v.id}</div>
                      </figcaption>
                    </figure>
                  ))}
                </div>
              )}
              {videos.length > PAGE && (
                <div className="flex items-center gap-2 text-sm">
                  <Button type="button" size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>
                    {t('Anterior')}
                  </Button>
                  <span className="text-muted-foreground text-xs">
                    {t('{{v}}–{{min}} de {{length}}', { v: page * PAGE + 1, min: Math.min((page + 1) * PAGE, videos.length), length: videos.length })}
                  </span>
                  <Button type="button" size="sm" variant="outline" disabled={(page + 1) * PAGE >= videos.length} onClick={() => setPage(page + 1)}>
                    {t('Siguiente')}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {d.images.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t('Imágenes ({{length}})', { length: d.images.length })}</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {d.images.slice(0, 24).map((i) => (
                  <figure key={i.id} className="overflow-hidden rounded-md border text-xs">
                    {i.url && <img src={i.url} alt={i.name ?? i.id} loading="lazy" className="aspect-square w-full bg-slate-100 dark:bg-slate-800 object-cover" />}
                    <figcaption className="truncate p-2" title={i.name ?? i.id}>
                      {i.name ?? i.id}
                    </figcaption>
                  </figure>
                ))}
              </CardContent>
            </Card>
          )}

          {d.portfolios.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t('Portfolios creativos')}</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="divide-y rounded-md border text-sm">
                  {d.portfolios.map((p) => (
                    <li key={p.id} className="p-2">
                      <span className="font-medium">{p.name ?? p.id}</span> <span className="text-muted-foreground text-xs">{p.type ?? ''}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  )
}

function Fatigue({ ctx }: { ctx: AdsContext }) {
  const [days, setDays] = useState(14)
  const data = useAsync(() => tiktokAds.fatigue(ctx.advertiserId, days), [ctx.advertiserId, days])
  const d = data.data
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Analizar los últimos')}</span>
          <select className={SELECT} value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 14, 21, 30, 60].map((n) => (
              <option key={n} value={n}>
                {t('{{n}} días', { n })}</option>
            ))}
          </select>
        </label>
        <p className="text-muted-foreground max-w-xl text-xs">
          {t('Compara el CTR de la primera mitad del periodo con el de la segunda, por anuncio. Un anuncio es «fatigado» si su CTR cae 25 % o más (con al menos 1,000 impresiones en cada mitad); «en riesgo» desde 12 %.')}
        </p>
      </div>
      <ErrorAlert message={data.error} />
      <Problems list={d?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi title={t('Fatigados')} value={String(d.summary.fatigado)} className={d.summary.fatigado ? 'text-red-700 dark:text-red-300' : ''} />
            <Kpi title={t('En riesgo')} value={String(d.summary.en_riesgo)} className={d.summary.en_riesgo ? 'text-amber-700 dark:text-amber-300' : ''} />
            <Kpi title={t('Estables')} value={String(d.summary.estable)} />
            <Kpi title={t('Sin datos suficientes')} value={String(d.summary.sin_datos)} />
          </div>
          {d.items.length === 0 ? (
            <Callout tone="info">{t('No hay anuncios con entrega en este periodo, así que no hay nada que analizar todavía.')}</Callout>
          ) : (
            <DataTable
              maxHeight="max-h-[30rem]"
              head={
                <>
                  <th className={TH}>{t('Anuncio')}</th>
                  <th className={TH}>{t('Diagnóstico')}</th>
                  <th className={`${TH} text-right`}>{t('CTR inicial')}</th>
                  <th className={`${TH} text-right`}>{t('CTR reciente')}</th>
                  <th className={`${TH} text-right`}>{t('Caída')}</th>
                  <th className={`${TH} text-right`}>{t('Cambio de CPM')}</th>
                  <th className={`${TH} text-right`}>{t('Gasto')}</th>
                  <th className={`${TH} text-right`}>{t('Conversiones')}</th>
                </>
              }
            >
              {d.items.map((r) => (
                <tr key={r.ad_id} className="border-t">
                  <td className={TD}>
                    <div className="font-medium">{r.name ?? r.ad_id}</div>
                    <div className="text-muted-foreground font-mono text-[10px]">
                      {r.ad_id}
                      {r.video_id ? ` · video ${r.video_id}` : ''}
                    </div>
                  </td>
                  <td className={TD}>
                    <FatiguePill state={r.status} />
                    <span className="text-muted-foreground ml-2 text-[10px]">{t('{{days}} días con datos', { days: r.days })}</span>
                  </td>
                  <td className={`${TD} text-right tabular-nums`}>{formatMetric('pct', r.ctr_early)}</td>
                  <td className={`${TD} text-right tabular-nums`}>{formatMetric('pct', r.ctr_recent)}</td>
                  <td className={`${TD} text-right tabular-nums`}>{r.ctr_drop == null ? '—' : `${(r.ctr_drop * 100).toFixed(0)}%`}</td>
                  <td className={`${TD} text-right tabular-nums`}>{r.cpm_change == null ? '—' : `${(r.cpm_change * 100).toFixed(0)}%`}</td>
                  <td className={`${TD} text-right tabular-nums`}>{formatMoney(r.spend)}</td>
                  <td className={`${TD} text-right tabular-nums`}>{formatInt(r.conversion)}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </>
      )}
    </div>
  )
}

function Upload({ ctx }: { ctx: AdsContext }) {
  const [kind, setKind] = useState<'video' | 'image'>('video')
  const [mode, setMode] = useState<'url' | 'file'>('url')
  const [url, setUrl] = useState('')
  const [name, setName] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const limit = kind === 'video' ? 200 * MB : 10 * MB
  const tooBig = file !== null && file.size > limit
  const urlValid = /^https:\/\/\S+$/.test(url.trim())
  const ready = ctx.canWrite && (mode === 'url' ? urlValid && name.trim() !== '' : file !== null && !tooBig)

  async function send() {
    if (mode === 'url') await tiktokAds.uploadByUrl(ctx.advertiserId, { kind, url: url.trim(), file_name: name.trim() })
    else if (file) await tiktokAds.uploadFile(ctx.advertiserId, kind, file)
    setNotice(t('Archivo enviado a la biblioteca de TikTok. Puede tardar unos minutos en aparecer (TikTok lo revisa).'))
    setUrl('')
    setName('')
    setFile(null)
  }

  return (
    <div className="space-y-4">
      <ReadOnlyNote canManage={ctx.status.can_manage} readOnly={ctx.status.read_only} />
      {notice && <Callout tone="info">{notice}</Callout>}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Subir a la biblioteca de creativos')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Tipo')}</span>
              <select className={SELECT} value={kind} onChange={(e) => setKind(e.target.value as 'video' | 'image')}>
                <option value="video">{t('Video (máx. 200 MB)')}</option>
                <option value="image">{t('Imagen (máx. 10 MB)')}</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Origen')}</span>
              <select className={SELECT} value={mode} onChange={(e) => setMode(e.target.value as 'url' | 'file')}>
                <option value="url">{t('Desde una URL https')}</option>
                <option value="file">{t('Desde mi equipo')}</option>
              </select>
            </label>
          </div>
          {mode === 'url' ? (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('URL del archivo (https)')}</span>
                <Input className="w-96" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={t('https://…/video.mp4')} aria-invalid={url !== '' && !urlValid} />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Nombre en la biblioteca')}</span>
                <Input className="w-64" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
              </label>
            </div>
          ) : (
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Archivo')}</span>
              <input type="file" accept={kind === 'video' ? 'video/mp4,video/quicktime,video/webm' : 'image/png,image/jpeg'} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              {tooBig && <span className="text-xs text-red-700 dark:text-red-300">{t('El archivo pasa el límite de {{v}} MB.', { v: limit / MB })}</span>}
            </label>
          )}
          <Button type="button" disabled={!ready} onClick={() => setConfirm(true)}>
            {t('Revisar y subir')}
          </Button>
        </CardContent>
      </Card>
      <ConfirmDialog
        open={confirm}
        title={t('Subir creativo')}
        lines={[
          { label: t('Tipo'), value: kind === 'video' ? t('Video') : t('Imagen') },
          { label: t('Origen'), value: mode === 'url' ? url.trim() : `${file?.name ?? ''} (${bytes(file?.size ?? null)})` },
          ...(mode === 'url' ? [{ label: t('Nombre'), value: name.trim() }] : []),
        ]}
        onConfirm={send}
        onClose={() => setConfirm(false)}
      />
    </div>
  )
}

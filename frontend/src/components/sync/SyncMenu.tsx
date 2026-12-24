// Actualización manual de datos: un botón (en el menú lateral y en el menú móvil) que abre un panel para elegir qué plataformas
// se leen ahora (TikTok Shop, Walmart, Amazon…) sin esperar a la actualización automática (cada pocas horas). El backend lanza la
// lectura en segundo plano (`POST /api/sync/run`) y este panel sigue el avance consultando `GET /api/sync/status`. Solo se muestra
// con el permiso `sync.run`. Los nombres de las plataformas viven aquí (se traducen con t()); el backend solo manda códigos.
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  api,
  type SyncPlatform,
  type SyncRunResponse,
  type SyncStatusResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { t } from "@/i18n";

type Row = SyncStatusResponse["sources"][number];

const PLATFORMS: { id: SyncPlatform; name: () => string }[] = [
  { id: "tiktok_shop", name: () => t("TikTok Shop") },
  { id: "tiktok_ads", name: () => t("TikTok Ads (publicidad)") },
  { id: "tiktok_organic", name: () => t("TikTok orgánico y Creator") },
  { id: "walmart", name: () => t("Walmart") },
  { id: "amazon", name: () => t("Amazon") },
  { id: "redo", name: () => t("Redo (etiquetas)") },
  { id: "simulator", name: () => t("Simulador de inventario") },
];

const FAST_POLL_MS = 4000;
const IDLE_POLL_MS = 60000;

type PlatformState = {
  id: SyncPlatform;
  configured: boolean;
  running: boolean;
  failed: boolean;
  /** Lectura más antigua entre las fuentes configuradas de la plataforma (la que manda para decir "al día"). */
  oldest: Date | null;
};

function summarize(rows: Row[]): PlatformState[] {
  return PLATFORMS.map(({ id }) => {
    const mine = rows.filter((r) => r.platform === id && r.configured);
    const finished = mine.map((r) =>
      r.finished_at ? new Date(r.finished_at).getTime() : null,
    );
    const known = finished.filter((d): d is number => d !== null);
    return {
      id,
      configured: mine.length > 0,
      running: mine.some((r) => r.status === "running"),
      failed: mine.some((r) => r.status === "failed"),
      oldest:
        known.length && known.length === finished.length
          ? new Date(Math.min(...known))
          : null,
    };
  });
}

function ago(date: Date, now: number): string {
  const minutes = Math.max(0, Math.round((now - date.getTime()) / 60000));
  if (minutes < 1) return t("ahora");
  if (minutes < 60) return t("hace {{n}} min", { n: minutes });
  if (minutes < 1440) return t("hace {{n}} h", { n: Math.round(minutes / 60) });
  return t("hace {{n}} d", { n: Math.round(minutes / 1440) });
}

export function SyncMenu({
  compact = false,
  tip,
}: {
  compact?: boolean;
  tip?: Record<string, unknown>;
}) {
  const { can } = useAuth();
  const allowed = can("sync.run");
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<SyncStatusResponse | null>(null);
  const [picked, setPicked] = useState<Set<SyncPlatform> | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SyncRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [launchedAt, setLaunchedAt] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await api.syncStatus());
      setNow(Date.now());
    } catch {
      /* el panel sigue con lo último que tenía; el aviso de error es solo al lanzar */
    }
  }, []);

  const states = useMemo(
    () => (status ? summarize(status.sources) : []),
    [status],
  );
  const anyRunning = states.some((s) => s.running);

  useEffect(() => {
    if (!allowed) return;
    void refresh();
    const id = window.setInterval(
      () => void refresh(),
      open && anyRunning ? FAST_POLL_MS : IDLE_POLL_MS,
    );
    return () => window.clearInterval(id);
  }, [allowed, open, anyRunning, refresh]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!allowed) return null;

  const configured = states.filter((s) => s.configured).map((s) => s.id);
  const selection = picked ?? new Set(configured); // por defecto, todo lo configurado
  const chosen = configured.filter((id) => selection.has(id));
  const toggle = (id: SyncPlatform) => {
    const next = new Set(selection);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };

  const launch = async () => {
    if (!chosen.length || busy) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setLaunchedAt(Date.now());
      setResult(await api.syncRun(chosen));
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const label = t("Actualizar datos");
  const spinning = anyRunning || busy;
  // Plataformas lanzadas que aún esperan su turno (se leen en paralelo, pero Redo y el simulador van al final).
  const waiting = (s: PlatformState | undefined) =>
    !!s &&
    !!launchedAt &&
    (anyRunning || busy) &&
    !!result?.platforms.includes(s.id) &&
    !s.running &&
    (!s.oldest || s.oldest.getTime() < launchedAt - 60000);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        data-tour="sync-menu"
        aria-label={label}
        aria-haspopup="dialog"
        {...tip}
        className={
          compact
            ? "flex size-9 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-slate-700/60 hover:text-white"
            : "mt-3 flex w-full items-center gap-2 rounded-md px-1 py-1 text-slate-300 transition-colors hover:text-white"
        }
      >
        <RefreshCw
          className={`size-4 ${spinning ? "animate-spin motion-reduce:animate-none" : ""}`}
        />
        {!compact && <span>{spinning ? t("Actualizando datos…") : label}</span>}
      </button>

      {open &&
        createPortal(
          <div
            className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4"
            onClick={() => setOpen(false)}
          >
            <div
              role="dialog"
              aria-modal="true"
              aria-label={label}
              onClick={(e) => e.stopPropagation()}
              className="bg-background text-foreground w-full max-w-md rounded-lg border p-5 shadow-xl"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold">{label}</h2>
                  <p className="text-muted-foreground mt-0.5 text-xs">
                    {status?.auto_enabled
                      ? t(
                          "Se actualiza sola cada {{h}} h. Aquí puedes forzar una lectura ahora.",
                          {
                            h: Math.max(
                              1,
                              Math.round(status.interval_minutes / 60),
                            ),
                          },
                        )
                      : t(
                          "La actualización automática está apagada: usa este panel para leer los datos.",
                        )}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label={t("Cerrar")}
                  className="text-muted-foreground hover:text-foreground"
                >
                  <X className="size-4" />
                </button>
              </div>

              <ul className="mt-4 divide-y rounded-md border">
                {PLATFORMS.map(({ id, name }) => {
                  const s = states.find((x) => x.id === id);
                  const disabled = !s?.configured;
                  return (
                    <li key={id}>
                      <label
                        className={`flex items-center gap-3 px-3 py-2 text-sm ${disabled ? "opacity-50" : "cursor-pointer"}`}
                      >
                        <input
                          type="checkbox"
                          className="size-4"
                          disabled={disabled}
                          checked={!disabled && selection.has(id)}
                          onChange={() => toggle(id)}
                        />
                        <span className="flex-1">{name()}</span>
                        <span className="text-muted-foreground flex items-center gap-1 text-xs">
                          {disabled ? (
                            t("sin configurar")
                          ) : s?.running ? (
                            <>
                              <Loader2 className="size-3 animate-spin motion-reduce:animate-none" />{" "}
                              {t("leyendo…")}
                            </>
                          ) : s?.failed ? (
                            <>
                              <AlertTriangle className="size-3 text-amber-500" />{" "}
                              {t("falló la última lectura")}
                            </>
                          ) : waiting(s) ? (
                            t("en cola")
                          ) : s?.oldest ? (
                            <>
                              <CheckCircle2 className="size-3 text-emerald-500" />{" "}
                              {ago(s.oldest, now)}
                            </>
                          ) : (
                            t("sin lecturas")
                          )}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>

              {result && (
                <p className="text-muted-foreground mt-3 text-xs" role="status">
                  {result.started.length
                    ? t("Lectura iniciada. Se ve el avance aquí mismo.")
                    : t(
                        "No se inició nada: lo elegido ya se está leyendo o no está configurado.",
                      )}
                  {Object.values(result.skipped).includes("already_running") &&
                    " " + t("Algunas fuentes ya se estaban leyendo.")}
                </p>
              )}
              {error && (
                <p className="mt-3 text-xs text-red-600" role="alert">
                  {error}
                </p>
              )}

              <div className="mt-4 flex items-center justify-between gap-2">
                <button
                  type="button"
                  className="text-muted-foreground hover:text-foreground text-xs underline"
                  onClick={() =>
                    setPicked(
                      chosen.length === configured.length
                        ? new Set()
                        : new Set(configured),
                    )
                  }
                >
                  {chosen.length === configured.length
                    ? t("Quitar todas")
                    : t("Elegir todas")}
                </button>
                <button
                  type="button"
                  onClick={() => void launch()}
                  disabled={!chosen.length || busy}
                  className="bg-primary text-primary-foreground rounded-md px-3 py-1.5 text-sm font-medium disabled:opacity-50"
                >
                  {busy
                    ? t("Actualizando…")
                    : t("Actualizar seleccionadas ({{n}})", {
                        n: chosen.length,
                      })}
                </button>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}

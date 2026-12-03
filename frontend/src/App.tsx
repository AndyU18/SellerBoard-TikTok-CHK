import {
  BadgeDollarSign,
  BarChart3,
  Banknote,
  Bell,
  Boxes,
  Calculator,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Clock,
  Coins,
  DollarSign,
  FileSpreadsheet,
  Filter,
  GitCompareArrows,
  Gift,
  Hourglass,
  LayoutDashboard,
  Download,
  Layers,
  Link2,
  ListChecks,
  ListOrdered,
  LogOut,
  Mail,
  Megaphone,
  ChartPie,
  Rocket,
  Music2,
  Package,
  PackageCheck,
  Radio,
  ReceiptText,
  Ruler,
  Scale,
  ScrollText,
  Ship,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Store,
  Tag,
  Target,
  TrendingUp,
  Trophy,
  Truck,
  Undo2,
  Upload,
  Users as UsersIcon,
  Video,
  Wallet,
  Warehouse,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { LanguageToggle } from '@/components/LanguageToggle'
import { ScopeBar } from '@/components/ScopeBar'
import { loadAlerts } from '@/lib/alerts'
import { useAuth } from '@/lib/auth'
import { ScopeProvider } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { Alerts } from '@/pages/Alerts'
import { Assistant } from '@/pages/Assistant'
import { Cashflow } from '@/pages/Cashflow'
import { DataQuality } from '@/pages/DataQuality'
import { ExportCenter } from '@/pages/Export'
import { TikTokMonthlyReport } from '@/pages/TikTokMonthlyReport'
import { Notifications } from '@/pages/Notifications'
import { SkuManager } from '@/pages/SkuManager'
import { Costs } from '@/pages/Costs'
import { Creatives } from '@/pages/Creatives'
import { Dashboard } from '@/pages/Dashboard'
import { Dayparting } from '@/pages/Dayparting'
import { Forecast } from '@/pages/Forecast'
import { Funnel } from '@/pages/Funnel'
import { Import } from '@/pages/Import'
import { Inventory } from '@/pages/Inventory'
import { Live } from '@/pages/Live'
import { Login } from '@/pages/Login'
import { Logistics } from '@/pages/Logistics'
import { Pareto } from '@/pages/Pareto'
import { Pnl } from '@/pages/Pnl'
import { Pricing } from '@/pages/Pricing'
import { Products } from '@/pages/Products'
import { Promotions } from '@/pages/Promotions'
import { PageHeader } from '@/components/PageHeader'
import { Ads } from '@/pages/Ads'
import { ActionCenter } from '@/pages/ActionCenter'
import { CostRisk } from '@/pages/CostRisk'
import { CreatorProfit } from '@/pages/CreatorProfit'
import { MinPrice } from '@/pages/MinPrice'
import { SampleStrategy } from '@/pages/SampleStrategy'
import { SettlementAging } from '@/pages/SettlementAging'
import { loadTikTokTab, saveTikTokTab, TIKTOK_MENU, type TikTokTab } from '@/components/tiktok/tiktokMenu'
import { SecurityHub } from '@/pages/SecurityHub'
import { TikTokHub } from '@/pages/TikTokHub'
import { TikTokAdsHub } from '@/pages/TikTokAdsHub'
import { VisualAnalysis } from '@/pages/VisualAnalysis'
import { WalmartHub } from '@/pages/WalmartHub'
import { OrderProfit } from '@/pages/OrderProfit'
import { SettlementBreakdown } from '@/pages/SettlementBreakdown'
import { Simulator } from '@/pages/Simulator'
import { RedoCorrections } from '@/pages/RedoCorrections'
import { Reconciliation } from '@/pages/Reconciliation'
import { RedoBilling } from '@/pages/RedoBilling'
import { RedoCharges } from '@/pages/RedoCharges'
import { RedoCosts } from '@/pages/RedoCosts'
import { RedoOverview } from '@/pages/RedoOverview'
import { Reorder } from '@/pages/Reorder'
import { Returns } from '@/pages/Returns'
import { Samples } from '@/pages/Samples'
import { Tariffs } from '@/pages/Tariffs'
import { Users } from '@/pages/Users'
import { Versus } from '@/pages/Versus'
import { msg, t } from '@/i18n'

type Page =
  | 'dashboard'
  | 'alerts'
  | 'assistant'
  | 'forecast'
  | 'pnl'
  | 'skus'
  | 'quality'
  | 'notifications'
  | 'export'
  | 'tiktokReport'
  | 'users'
  | 'pareto'
  | 'versus'
  | 'pricing'
  | 'tariffs'
  | 'promotions'
  | 'dayparting'
  | 'cashflow'
  | 'reconciliation'
  | 'ads'
  | 'walmart'
  | 'tiktok'
  | 'tiktokAds'
  | 'visual'
  | 'security'
  | 'actionCenter'
  | 'costRisk'
  | 'settlementAging'
  | 'sampleStrategy'
  | 'minPrice'
  | 'orderProfit'
  | 'simulator'
  | 'settlements'
  | 'creatorProfit'
  | 'redoCorrections'
  | 'redo'
  | 'redoCosts'
  | 'redoBilling'
  | 'redoCharges'
  | 'returns'
  | 'logistics'
  | 'inventory'
  | 'reorder'
  | 'samples'
  | 'creatives'
  | 'funnel'
  | 'live'
  | 'products'
  | 'costs'
  | 'import'

type NavItem = { id: Page; label: string; icon: ReactNode; permission: string; group: string }

const icon = 'size-4'
// El orden del arreglo es el del menú; los grupos se dibujan cuando cambia `group`.
const NAV: NavItem[] = [
  { group: msg('Resumen'), id: 'dashboard', label: msg('Resumen ejecutivo'), icon: <LayoutDashboard className={icon} />, permission: 'profit.view' },
  { group: msg('Canales'), id: 'tiktok', label: msg('TikTok'), icon: <Music2 className={icon} />, permission: 'profit.view' },
  { group: msg('Canales'), id: 'tiktokAds', label: msg('TikTok Ads'), icon: <Rocket className={icon} />, permission: 'profit.view' },
  { group: msg('Canales'), id: 'walmart', label: msg('Walmart'), icon: <Store className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'visual', label: msg('Análisis visual'), icon: <ChartPie className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'actionCenter', label: msg('Centro de acciones'), icon: <ListChecks className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'alerts', label: msg('Alertas'), icon: <Bell className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'assistant', label: msg('Asistente'), icon: <Sparkles className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'forecast', label: msg('Pronóstico y metas'), icon: <TrendingUp className={icon} />, permission: 'profit.view' },
  { group: msg('Resumen'), id: 'pnl', label: msg('Estado de resultados'), icon: <ScrollText className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'pareto', label: msg('Pareto ABC'), icon: <BarChart3 className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'versus', label: msg('Versus'), icon: <GitCompareArrows className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'pricing', label: msg('Precios'), icon: <DollarSign className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'tariffs', label: msg('Aranceles'), icon: <Ship className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'orderProfit', label: msg('Utilidad por orden'), icon: <ReceiptText className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'minPrice', label: msg('Precio mínimo real'), icon: <BadgeDollarSign className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'costRisk', label: msg('Utilidad en riesgo'), icon: <CircleAlert className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'simulator', label: msg('Simulador ¿y si…?'), icon: <SlidersHorizontal className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'ads', label: msg('Publicidad (TikTok Ads)'), icon: <Megaphone className={icon} />, permission: 'profit.view' },
  { group: msg('Rentabilidad'), id: 'promotions', label: msg('Promociones'), icon: <Tag className={icon} />, permission: 'profit.view' },
  { group: msg('Operación'), id: 'inventory', label: msg('Inventario'), icon: <Warehouse className={icon} />, permission: 'profit.view' },
  { group: msg('Operación'), id: 'reorder', label: msg('Reposición'), icon: <Boxes className={icon} />, permission: 'profit.view' },
  { group: msg('Operación'), id: 'logistics', label: msg('Logística'), icon: <Truck className={icon} />, permission: 'profit.view' },
  { group: msg('Operación'), id: 'returns', label: msg('Devoluciones'), icon: <Undo2 className={icon} />, permission: 'profit.view' },
  { group: msg('Operación'), id: 'dayparting', label: msg('Horas pico'), icon: <Clock className={icon} />, permission: 'profit.view' },
  { group: msg('Dinero'), id: 'cashflow', label: msg('Flujo de caja'), icon: <Banknote className={icon} />, permission: 'profit.view' },
  { group: msg('Dinero'), id: 'settlementAging', label: msg('Dinero atorado'), icon: <Hourglass className={icon} />, permission: 'profit.view' },
  { group: msg('Dinero'), id: 'settlements', label: msg('Desglose de liquidación'), icon: <Layers className={icon} />, permission: 'profit.view' },
  { group: msg('Dinero'), id: 'reconciliation', label: msg('Conciliación'), icon: <Scale className={icon} />, permission: 'profit.view' },
  { group: msg('Redo (etiquetas)'), id: 'redo', label: msg('Resumen de Redo'), icon: <PackageCheck className={icon} />, permission: 'profit.view' },
  { group: msg('Redo (etiquetas)'), id: 'redoCosts', label: msg('Costo por orden'), icon: <Calculator className={icon} />, permission: 'profit.view' },
  { group: msg('Redo (etiquetas)'), id: 'redoCorrections', label: msg('Correcciones por SKU'), icon: <Ruler className={icon} />, permission: 'profit.view' },
  { group: msg('Redo (etiquetas)'), id: 'redoBilling', label: msg('Facturación y saldo'), icon: <Wallet className={icon} />, permission: 'profit.view' },
  { group: msg('Redo (etiquetas)'), id: 'redoCharges', label: msg('Libro de cargos'), icon: <ListOrdered className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'sampleStrategy', label: msg('Política de muestras'), icon: <Target className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'creatorProfit', label: msg('Rentabilidad por creador'), icon: <Trophy className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'samples', label: msg('Muestras'), icon: <Gift className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'creatives', label: msg('Creativos'), icon: <Video className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'funnel', label: msg('Embudo'), icon: <Filter className={icon} />, permission: 'profit.view' },
  { group: msg('Creadores y tráfico'), id: 'live', label: msg('LIVE'), icon: <Radio className={icon} />, permission: 'profit.view' },
  { group: msg('Reportes'), id: 'tiktokReport', label: msg('Reporte mensual TikTok'), icon: <FileSpreadsheet className={icon} />, permission: 'profit.view' },
  { group: msg('Catálogo y datos'), id: 'products', label: msg('Productos'), icon: <Package className={icon} />, permission: 'catalog.view' },
  { group: msg('Catálogo y datos'), id: 'skus', label: msg('Gestor de SKU'), icon: <Link2 className={icon} />, permission: 'catalog.view' },
  { group: msg('Catálogo y datos'), id: 'quality', label: msg('Calidad de datos'), icon: <ShieldCheck className={icon} />, permission: 'profit.view' },
  { group: msg('Catálogo y datos'), id: 'notifications', label: msg('Notificaciones'), icon: <Mail className={icon} />, permission: 'settings.view' },
  { group: msg('Catálogo y datos'), id: 'costs', label: msg('Costos (COGS)'), icon: <Coins className={icon} />, permission: 'catalog.view' },
  { group: msg('Catálogo y datos'), id: 'export', label: msg('Exportar'), icon: <Download className={icon} />, permission: 'profit.view' },
  { group: msg('Catálogo y datos'), id: 'import', label: msg('Importar'), icon: <Upload className={icon} />, permission: 'import.run' },
  { group: msg('Administración'), id: 'security', label: msg('Seguridad'), icon: <ShieldAlert className={icon} />, permission: 'settings.view' },
  { group: msg('Administración'), id: 'users', label: msg('Usuarios'), icon: <UsersIcon className={icon} />, permission: 'users.view' },
]

/** Pantallas sin franja de indicadores (administración o sin relación con ventas). */
const NO_KPI_PAGES: Page[] = ['users', 'notifications', 'assistant', 'skus', 'export', 'tiktokReport', 'quality', 'tiktokAds']

/** Cuántas alertas críticas (o, si no hay, de atención) hay; se comparte la petición con la pantalla. */
function AlertBadge() {
  const alerts = useAsync(() => loadAlerts(), [])
  const counts = alerts.data?.counts
  const critical = counts?.critical ?? 0
  const total = critical || (counts?.warning ?? 0)
  if (!total) return null
  return (
    <span
      className={`ml-auto rounded-full px-2 py-0.5 text-xs font-medium text-white ${critical ? 'bg-red-600' : 'bg-amber-500'}`}
      title={critical ? t('{{critical}} alertas críticas', { critical }) : t('{{total}} alertas de atención', { total })}
    >
      {total}
    </span>
  )
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen items-center justify-center p-6 text-center text-sm">{children}</div>
}

export default function App() {
  const { session, me, accessError, can, signOut } = useAuth()
  const [page, setPage] = useState<Page>('dashboard')
  // Menú desplegable de TikTok: qué sección está abierta y si la lista está expandida.
  const [tiktokTab, setTiktokTab] = useState<TikTokTab>(loadTikTokTab)
  const [tiktokOpen, setTiktokOpen] = useState(false)
  const openTikTok = (tab: TikTokTab) => {
    setTiktokTab(tab)
    saveTikTokTab(tab)
    setTiktokOpen(true)
    setPage('tiktok')
  }

  if (session === undefined) return <Centered>{t('Cargando…')}</Centered>
  if (session === null) return <Login />

  if (!me) {
    return (
      <Centered>
        <div className="max-w-sm space-y-3">
          <p>{accessError ?? t('Cargando tu perfil…')}</p>
          {accessError && (
            <Button variant="outline" onClick={signOut}>
              {t('Cerrar sesión')}
            </Button>
          )}
        </div>
      </Centered>
    )
  }

  const nav = NAV.filter((n) => can(n.permission))
  if (nav.length === 0) {
    return (
      <Centered>
        <div className="max-w-sm space-y-3">
          <p className="font-medium">{t('Tu cuenta está pendiente de aprobación')}</p>
          <p className="text-muted-foreground">
            {t('Ya iniciaste sesión como {{email}}, pero todavía no tienes un rol. Pídele al Dueño que te lo asigne.', { email: me.email ?? '' })}
          </p>
          <Button variant="outline" onClick={signOut}>
            {t('Cerrar sesión')}
          </Button>
        </div>
      </Centered>
    )
  }
  const current = nav.some((n) => n.id === page) ? page : nav[0].id
  // Las pantallas pueden mandar al usuario a otra (p. ej. Calidad de datos -> Costos); solo si tiene permiso.
  const navigate = (id: string) => {
    if (!nav.some((n) => n.id === id)) return
    if (id === 'tiktok') setTiktokOpen(true)
    setPage(id as Page)
  }

  return (
    <ScopeProvider>
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col bg-slate-800 p-4 text-slate-100 md:flex">
        <div className="mb-4 text-lg font-bold tracking-tight">
          CHK <span className="text-amber-400">{t('Profit')}</span>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto pr-1" aria-label={t('Secciones')}>
          {nav.map((n, i) => (
            <div key={n.id}>
              {(i === 0 || nav[i - 1].group !== n.group) && (
                <div className="mt-3 mb-1 px-3 text-[11px] font-semibold tracking-wider text-slate-400 uppercase first:mt-0">
                  {t(n.group)}
                </div>
              )}
              <button
                onClick={() => {
                  if (n.id === 'tiktok') setTiktokOpen(current === 'tiktok' ? !tiktokOpen : true)
                  setPage(n.id)
                }}
                aria-current={current === n.id ? 'page' : undefined}
                aria-expanded={n.id === 'tiktok' ? tiktokOpen : undefined}
                className={`flex w-full items-center gap-2 rounded-md px-3 py-1.5 text-left text-sm transition-colors ${
                  current === n.id ? 'bg-slate-700 text-white' : 'text-slate-300 hover:bg-slate-700/60'
                }`}
              >
                {n.icon}
                {t(n.label)}
                {n.id === 'alerts' && <AlertBadge />}
                {n.id === 'tiktok' && (tiktokOpen ? <ChevronDown className="ml-auto size-4" /> : <ChevronRight className="ml-auto size-4" />)}
              </button>
              {n.id === 'tiktok' && tiktokOpen && (
                <div className="mt-0.5 mb-1 ml-3 space-y-0.5 border-l border-slate-600 pl-2" role="group" aria-label={t('Secciones de TikTok')}>
                  {TIKTOK_MENU.map((item, j) => (
                    <div key={item.id}>
                      {(j === 0 || TIKTOK_MENU[j - 1].group !== item.group) && (
                        <div className="mt-2 mb-0.5 px-2 text-[10px] font-semibold tracking-wider text-slate-500 uppercase">{t(item.group)}</div>
                      )}
                      <button
                        onClick={() => openTikTok(item.id)}
                        aria-current={current === 'tiktok' && tiktokTab === item.id ? 'page' : undefined}
                        className={`block w-full rounded px-2 py-1 text-left text-[13px] transition-colors ${
                          current === 'tiktok' && tiktokTab === item.id ? 'bg-slate-600 text-white' : 'text-slate-300 hover:bg-slate-700/60'
                        }`}
                      >
                        {t(item.label)}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className="border-t border-slate-700 pt-3 text-xs text-slate-300">
          <div className="truncate" title={me.email ?? ''}>
            {me.email}
          </div>
          <div className="text-slate-400">{me.roles.join(', ') || t('sin rol')}</div>
          <button onClick={signOut} className="mt-2 flex items-center gap-1 text-slate-300 hover:text-white">
            <LogOut className="size-3" /> {t('Salir')}
          </button>
          <LanguageToggle className="mt-3" />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <nav className="flex items-center gap-1 overflow-x-auto border-b bg-slate-800 p-2 md:hidden">
          {nav.map((n) => (
            <button
              key={n.id}
              onClick={() => setPage(n.id)}
              className={`shrink-0 rounded-md px-3 py-1.5 text-sm text-slate-100 ${current === n.id ? 'bg-slate-600' : ''}`}
            >
              {t(n.label)}
            </button>
          ))}
          <LanguageToggle className="ml-auto" />
          <button onClick={signOut} aria-label={t('Salir')} className="p-1.5 text-slate-300">
            <LogOut className="size-4" />
          </button>
        </nav>
        {current !== 'import' && current !== 'walmart' && current !== 'tiktok' && current !== 'security' && <ScopeBar />}
        {current !== 'import' && current !== 'walmart' && current !== 'tiktok' && current !== 'security' && (
          <PageHeader
            title={t(nav.find((n) => n.id === current)?.label ?? '')}
            showKpis={!NO_KPI_PAGES.includes(current)}
          />
        )}
        {/* El espacio Walmart trae su propia barra, encabezado y pestañas (todo filtrado a Walmart). */}
        {current === 'walmart' && <WalmartHub />}
        {/* TikTok: sus secciones están en la lista desplegable del menú lateral; todo se ve filtrado a TikTok Shop. */}
        {current === 'tiktok' && <TikTokHub tab={tiktokTab} onTab={openTikTok} />}
        <main className={current === 'walmart' || current === 'tiktok' ? 'hidden' : 'flex-1 p-6'}>
          {current === 'dashboard' && <Dashboard />}
          {current === 'alerts' && <Alerts />}
          {current === 'assistant' && <Assistant />}
          {current === 'forecast' && <Forecast />}
          {current === 'skus' && <SkuManager />}
          {current === 'quality' && <DataQuality onNavigate={(p) => navigate(p)} />}
          {current === 'notifications' && <Notifications />}
          {current === 'export' && <ExportCenter />}
          {current === 'tiktokReport' && <TikTokMonthlyReport />}
          {current === 'tiktokAds' && <TikTokAdsHub />}
          {current === 'visual' && <VisualAnalysis />}
          {current === 'users' && <Users />}
          {current === 'security' && <SecurityHub />}
          {current === 'pnl' && <Pnl />}
          {current === 'pareto' && <Pareto />}
          {current === 'versus' && <Versus />}
          {current === 'pricing' && <Pricing />}
          {current === 'tariffs' && <Tariffs />}
          {current === 'promotions' && <Promotions />}
          {current === 'dayparting' && <Dayparting />}
          {current === 'cashflow' && <Cashflow />}
          {current === 'reconciliation' && <Reconciliation />}
          {current === 'ads' && <Ads />}
          {current === 'actionCenter' && <ActionCenter onNavigate={navigate} />}
          {current === 'costRisk' && <CostRisk onNavigate={navigate} />}
          {current === 'settlementAging' && <SettlementAging />}
          {current === 'sampleStrategy' && <SampleStrategy onNavigate={navigate} />}
          {current === 'minPrice' && <MinPrice onNavigate={navigate} />}
          {current === 'orderProfit' && <OrderProfit />}
          {current === 'simulator' && <Simulator />}
          {current === 'settlements' && <SettlementBreakdown />}
          {current === 'creatorProfit' && <CreatorProfit />}
          {current === 'redoCorrections' && <RedoCorrections />}
          {current === 'redo' && <RedoOverview />}
          {current === 'redoCosts' && <RedoCosts />}
          {current === 'redoBilling' && <RedoBilling />}
          {current === 'redoCharges' && <RedoCharges />}
          {current === 'returns' && <Returns />}
          {current === 'logistics' && <Logistics />}
          {current === 'inventory' && <Inventory />}
          {current === 'reorder' && <Reorder />}
          {current === 'samples' && <Samples />}
          {current === 'creatives' && <Creatives />}
          {current === 'funnel' && <Funnel />}
          {current === 'live' && <Live />}
          {current === 'products' && <Products />}
          {current === 'costs' && <Costs />}
          {current === 'import' && <Import />}
        </main>
      </div>
    </div>
    </ScopeProvider>
  )
}

window.Pages = window.Pages || {}

const ROLE_LABELS = {
  admin: 'Администратор',
  dispatcher: 'Диспетчер',
  mechanic: 'Механик',
}

const NAV_ITEMS = [
  { section: 'Обзор' },
  { id: 'dashboard', label: 'Дашборд', icon: 'bi-speedometer2', roles: ['admin', 'dispatcher', 'mechanic'] },

  { section: 'Справочники и учёт' },
  { id: 'vehicles', label: 'Автопарк', icon: 'bi-truck-front', roles: ['admin', 'dispatcher', 'mechanic'] },
  { id: 'drivers', label: 'Водители', icon: 'bi-person-vcard', roles: ['admin', 'dispatcher'] },
  { id: 'clients', label: 'Клиенты и тарифы', icon: 'bi-building', roles: ['admin', 'dispatcher'] },
  { id: 'trips', label: 'Заявки и рейсы', icon: 'bi-signpost-split', roles: ['admin', 'dispatcher'] },
  { id: 'maintenance', label: 'Заправки и ТО', icon: 'bi-wrench-adjustable', roles: ['admin', 'mechanic'] },

  { section: 'Аналитика и система' },
  { id: 'reports', label: 'Отчёты (CSV / PDF)', icon: 'bi-bar-chart-line', roles: ['admin', 'dispatcher', 'mechanic'] },
  { id: 'admin', label: 'Администрирование', icon: 'bi-shield-lock', roles: ['admin'] },
]

let activeSection = 'dashboard'
let dashboardChart = null

const moneyFmt = new Intl.NumberFormat('ru-RU', {
  style: 'currency',
  currency: 'RUB',
  maximumFractionDigits: 0,
})

const numFmt = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 })

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function showLoginView() {
  activeSection = 'dashboard'
  document.getElementById('app-view').classList.add('d-none')
  document.getElementById('login-view').classList.remove('d-none')
}

function showAppView() {
  const user = Api.getUser()
  if (!user) {
    showLoginView()
    return
  }

  const allowedSection = NAV_ITEMS.some(
    (item) => item.id === activeSection && item.roles?.includes(user.role)
  )
  if (!allowedSection) {
    activeSection = 'dashboard'
  }

  document.getElementById('login-view').classList.add('d-none')
  document.getElementById('app-view').classList.remove('d-none')
  document.getElementById('current-user-name').textContent = user.full_name || user.username
  document.getElementById('current-user-role').textContent = ROLE_LABELS[user.role] || user.role

  renderSidebar(user.role)
  loadHealth()
  navigateTo(activeSection)
}

function renderSidebar(role) {
  const nav = document.getElementById('sidebar-nav')
  const html = []

  for (let i = 0; i < NAV_ITEMS.length; i++) {
    const item = NAV_ITEMS[i]
    if (item.section) {
      let hasVisible = false
      for (let j = i + 1; j < NAV_ITEMS.length && !NAV_ITEMS[j].section; j++) {
        if (NAV_ITEMS[j].roles.includes(role)) {
          hasVisible = true
          break
        }
      }
      if (hasVisible) {
        html.push(`<div class="sidebar-section">${escapeHtml(item.section)}</div>`)
      }
      continue
    }

    if (!item.roles.includes(role)) continue

    const activeClass = item.id === activeSection ? 'active' : ''
    html.push(`
      <button class="sidebar-link ${activeClass}" data-section="${item.id}">
        <i class="bi ${item.icon}"></i>
        <span>${escapeHtml(item.label)}</span>
      </button>
    `)
  }

  nav.innerHTML = html.join('')
  nav.querySelectorAll('.sidebar-link').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.section))
  })
}

async function loadHealth() {
  const container = document.getElementById('health-badges')
  try {
    const health = await Api.request('/health')
    const pgOk = health.database === 'connected'
    const redisOk = health.redis === 'connected'
    container.innerHTML = `
      <span class="badge rounded-pill ${pgOk ? 'text-bg-success' : 'text-bg-danger'}">
        <i class="bi bi-database-check me-1"></i>PostgreSQL: ${pgOk ? 'OK' : 'Ошибка'}
      </span>
      <span class="badge rounded-pill ${redisOk ? 'text-bg-success' : 'text-bg-warning'}">
        <i class="bi bi-lightning-charge me-1"></i>Redis: ${redisOk ? 'OK' : 'Недоступен'}
      </span>
    `
  } catch {
    container.innerHTML = `<span class="badge rounded-pill text-bg-danger">API недоступен</span>`
  }
}

function navigateTo(sectionId) {
  activeSection = sectionId
  const user = Api.getUser()
  if (user) {
    renderSidebar(user.role)
  }

  const meta = NAV_ITEMS.find((x) => x.id === sectionId)
  document.getElementById('page-title').textContent = meta ? meta.label : 'Раздел'

  if (sectionId === 'dashboard') {
    renderDashboard(false)
    return
  }

  if (window.Pages && typeof window.Pages[sectionId] === 'function') {
    window.Pages[sectionId]()
    return
  }

  document.getElementById('page-content').innerHTML = `
    <div class="panel-card">
      <h3 class="h6 fw-bold mb-2">${escapeHtml(meta ? meta.label : sectionId)}</h3>
      <p class="text-secondary mb-0">
        Раздел находится в разработке и будет подключён в ближайшем коммите.
      </p>
    </div>
  `
}

async function renderMechanicDashboard(forceRefresh = false) {
  const content = document.getElementById('page-content')
  content.innerHTML = UI.loadingHtml('Загрузка технической сводки автопарка...')

  const STATUS_META = {
    overdue: { label: 'Просрочено', badge: 'text-bg-danger', color: '#dc3545', order: 0 },
    soon: { label: 'Скоро ТО', badge: 'text-bg-warning', color: '#f59e0b', order: 1 },
    no_records: { label: 'Нет записей', badge: 'text-bg-secondary', color: '#6c757d', order: 2 },
    ok: { label: 'В норме', badge: 'text-bg-success', color: '#198754', order: 3 },
  }

  try {
    const report = await Api.request(`/api/reports/maintenance-control?refresh=${forceRefresh}`)
    const items = [...(report.items || [])].sort(
      (a, b) =>
        (STATUS_META[a.maintenance_status]?.order ?? 9) -
        (STATUS_META[b.maintenance_status]?.order ?? 9)
    )

    const counts = { overdue: 0, soon: 0, ok: 0, no_records: 0 }
    items.forEach((r) => {
      if (counts[r.maintenance_status] !== undefined) counts[r.maintenance_status] += 1
    })
    const totalMaintCost = items.reduce((sum, r) => sum + Number(r.total_maintenance_cost || 0), 0)

    const cacheBadge = report.cached
      ? `<span class="badge text-bg-info"><i class="bi bi-lightning-fill me-1"></i>Из кэша Redis</span>`
      : `<span class="badge text-bg-secondary"><i class="bi bi-database me-1"></i>Свежий расчёт БД</span>`

    content.innerHTML = `
      <div class="row g-3 mb-4">
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Всего ТС в парке</div>
            <div class="kpi-value">${items.length}</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Просрочено ТО</div>
            <div class="kpi-value text-danger">${counts.overdue}</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Приближается ТО</div>
            <div class="kpi-value text-warning">${counts.soon}</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Затраты на ТО и ремонты</div>
            <div class="kpi-value text-primary">${moneyFmt.format(totalMaintCost)}</div>
          </div>
        </div>
      </div>

      <div class="panel-card mb-4">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <div class="d-flex align-items-center gap-2">
            <h3 class="h6 fw-bold mb-0">Состояние автопарка по регламенту ТО</h3>
            ${cacheBadge}
          </div>
          <div class="d-flex gap-2">
            <button id="btn-go-maint" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-wrench-adjustable me-1"></i>Перейти в ТО и заправки
            </button>
            <button id="btn-refresh-dash" class="btn btn-outline-secondary btn-sm">
              <i class="bi bi-arrow-clockwise me-1"></i>Пересчитать
            </button>
            <button id="btn-export-pdf" class="btn btn-primary btn-sm">
              <i class="bi bi-file-earmark-pdf me-1"></i>Скачать PDF
            </button>
          </div>
        </div>
        <div style="height: 270px">
          <canvas id="dashboard-chart"></canvas>
        </div>
      </div>

      <div class="panel-card">
        <h3 class="h6 fw-bold mb-3">Приоритетный список машин на обслуживание</h3>
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>Госномер</th>
                <th>Модель</th>
                <th>Статус</th>
                <th>Последнее ТО</th>
                <th class="text-end">С последнего ТО</th>
                <th class="text-end">Регламент</th>
              </tr>
            </thead>
            <tbody>
              ${items
                .slice(0, 15)
                .map((row) => {
                  const sm = STATUS_META[row.maintenance_status] || {
                    label: row.maintenance_status,
                    badge: 'text-bg-light',
                  }
                  return `
                    <tr>
                      <td><span class="badge text-bg-light border text-dark font-monospace">${escapeHtml(row.plate_number)}</span></td>
                      <td class="fw-medium">${escapeHtml(row.model_name)}</td>
                      <td><span class="badge ${sm.badge}">${sm.label}</span></td>
                      <td class="small text-nowrap">
                        ${row.last_service_date ? `${UI.formatDate(row.last_service_date)} (${UI.formatNumber(row.last_service_mileage)} км)` : '—'}
                      </td>
                      <td class="text-end small text-nowrap">
                        ${row.km_since_service !== null ? `<strong>${UI.formatNumber(row.km_since_service)} км</strong> / ${row.days_since_service} дн.` : '—'}
                      </td>
                      <td class="text-end small text-secondary text-nowrap">
                        ${UI.formatNumber(row.service_interval_km)} км / ${row.service_interval_days} дн.
                      </td>
                    </tr>
                  `
                })
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `

    document.getElementById('btn-go-maint').addEventListener('click', () => navigateTo('maintenance'))
    document.getElementById('btn-refresh-dash').addEventListener('click', () => renderMechanicDashboard(true))
    document.getElementById('btn-export-pdf').addEventListener('click', async () => {
      try {
        await Api.downloadFile('/api/reports/maintenance-control/export?format=pdf', 'maintenance_control.pdf')
      } catch (err) {
        UI.toast(err.message, 'danger')
      }
    })

    const ctx = document.getElementById('dashboard-chart')
    if (dashboardChart) dashboardChart.destroy()
    const keys = ['overdue', 'soon', 'ok', 'no_records']
    dashboardChart = new Chart(ctx, {
      type: 'doughnut',
      data: {
        labels: keys.map((k) => `${STATUS_META[k].label} (${counts[k]})`),
        datasets: [
          {
            data: keys.map((k) => counts[k]),
            backgroundColor: keys.map((k) => STATUS_META[k].color),
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: 'right' } },
      },
    })
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

async function renderDashboard(forceRefresh = false) {
  if (Api.getUser()?.role === 'mechanic') {
    return renderMechanicDashboard(forceRefresh)
  }

  const content = document.getElementById('page-content')
  content.innerHTML = UI.loadingHtml('Загрузка данных дашборда...')

  try {
    const report = await Api.request(`/api/reports/client-revenue?limit=10&refresh=${forceRefresh}`)
    const items = report.items || []

    const totalRevenue = items.reduce((sum, r) => sum + Number(r.total_revenue || 0), 0)
    const totalTrips = items.reduce((sum, r) => sum + Number(r.trips_count || 0), 0)
    const totalWeightTons = items.reduce((sum, r) => sum + Number(r.total_weight_kg || 0), 0) / 1000

    const cacheBadge = report.cached
      ? `<span class="badge text-bg-info"><i class="bi bi-lightning-fill me-1"></i>Из кэша Redis</span>`
      : `<span class="badge text-bg-secondary"><i class="bi bi-database me-1"></i>Свежий расчёт БД</span>`

    content.innerHTML = `
      <div class="row g-3 mb-4">
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Топ клиентов в выборке</div>
            <div class="kpi-value">${items.length}</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Рейсов (топ-10 клиентов)</div>
            <div class="kpi-value">${totalTrips}</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Общий вес груза</div>
            <div class="kpi-value">${numFmt.format(totalWeightTons)} т</div>
          </div>
        </div>
        <div class="col-md-3">
          <div class="kpi-card">
            <div class="kpi-label">Выручка (топ-10)</div>
            <div class="kpi-value text-primary">${moneyFmt.format(totalRevenue)}</div>
          </div>
        </div>
      </div>

      <div class="panel-card mb-4">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <div class="d-flex align-items-center gap-2">
            <h3 class="h6 fw-bold mb-0">Топ-10 клиентов по выручке</h3>
            ${cacheBadge}
          </div>
          <div class="d-flex gap-2">
            <button id="btn-refresh-dash" class="btn btn-outline-secondary btn-sm">
              <i class="bi bi-arrow-clockwise me-1"></i>Пересчитать (без кэша)
            </button>
            <button id="btn-export-pdf" class="btn btn-primary btn-sm">
              <i class="bi bi-file-earmark-pdf me-1"></i>Скачать PDF
            </button>
          </div>
        </div>
        <div style="height: 300px">
          <canvas id="dashboard-chart"></canvas>
        </div>
      </div>

      <div class="panel-card">
        <h3 class="h6 fw-bold mb-3">Детализация по клиентам</h3>
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Клиент</th>
                <th class="text-end">Заявок</th>
                <th class="text-end">Рейсов</th>
                <th class="text-end">Вес (кг)</th>
                <th class="text-end">Выручка</th>
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (row) => `
                <tr>
                  <td class="text-secondary">${escapeHtml(row.client_id)}</td>
                  <td class="fw-medium">${escapeHtml(row.client_name)}</td>
                  <td class="text-end">${escapeHtml(row.requests_count)}</td>
                  <td class="text-end">${escapeHtml(row.trips_count)}</td>
                  <td class="text-end">${numFmt.format(Number(row.total_weight_kg || 0))}</td>
                  <td class="text-end fw-semibold">${moneyFmt.format(Number(row.total_revenue || 0))}</td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>
    `

    document.getElementById('btn-refresh-dash').addEventListener('click', () => renderDashboard(true))
    document.getElementById('btn-export-pdf').addEventListener('click', async () => {
      try {
        await Api.downloadFile('/api/reports/client-revenue/export?format=pdf', 'client_revenue.pdf')
      } catch (err) {
        UI.toast(err.message, 'danger')
      }
    })

    const ctx = document.getElementById('dashboard-chart')
    if (dashboardChart) {
      dashboardChart.destroy()
    }
    dashboardChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: items.map((r) =>
          r.client_name.length > 24 ? `${r.client_name.slice(0, 24)}…` : r.client_name
        ),
        datasets: [
          {
            label: 'Выручка (руб.)',
            data: items.map((r) => Number(r.total_revenue || 0)),
            backgroundColor: 'rgba(37, 99, 235, 0.82)',
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              callback: (val) => `${Math.round(val / 1000)} тыс.`,
            },
          },
        },
      },
    })
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const loginForm = document.getElementById('login-form')
  const loginError = document.getElementById('login-error')
  const loginSubmit = document.getElementById('login-submit')

  loginForm.addEventListener('submit', async (e) => {
    e.preventDefault()
    loginError.classList.add('d-none')
    loginSubmit.disabled = true

    const username = document.getElementById('login-username').value.trim()
    const password = document.getElementById('login-password').value

    try {
      await Api.login(username, password)
      loginForm.reset()
      activeSection = 'dashboard'
      showAppView()
    } catch (err) {
      loginError.textContent = err.message
      loginError.classList.remove('d-none')
    } finally {
      loginSubmit.disabled = false
    }
  })

  document.getElementById('logout-btn').addEventListener('click', async () => {
    await Api.logout()
    showLoginView()
  })

  window.addEventListener('auth:unauthorized', () => showLoginView())

  if (Api.getToken() && Api.getUser()) {
    showAppView()
  } else {
    showLoginView()
  }
})

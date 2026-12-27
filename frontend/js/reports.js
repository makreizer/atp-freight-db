window.Pages = window.Pages || {}

let activeReportChart = null

window.Pages.reports = async function renderReportsPage() {
  const content = document.getElementById('page-content')
  const role = Api.getUser()?.role || ''

  const ALL_REPORTS = [
    {
      id: 'client-revenue',
      label: 'Выручка по клиентам',
      icon: 'bi-building',
      hasLimit: true,
      hasStatus: false,
      roles: ['admin', 'dispatcher'],
    },
    {
      id: 'fleet-utilization',
      label: 'Загрузка автопарка',
      icon: 'bi-truck',
      hasLimit: false,
      hasStatus: false,
      roles: ['admin', 'dispatcher', 'mechanic'],
    },
    {
      id: 'fuel-analysis',
      label: 'Расход топлива',
      icon: 'bi-fuel-pump',
      hasLimit: false,
      hasStatus: false,
      roles: ['admin', 'mechanic'],
    },
    {
      id: 'maintenance-control',
      label: 'Контроль ТО',
      icon: 'bi-wrench-adjustable',
      hasLimit: false,
      hasStatus: true,
      roles: ['admin', 'dispatcher', 'mechanic'],
    },
    {
      id: 'driver-performance',
      label: 'Работа водителей',
      icon: 'bi-person-check',
      hasLimit: true,
      hasStatus: false,
      roles: ['admin', 'dispatcher'],
    },
  ]

  const REPORTS = ALL_REPORTS.filter((r) => r.roles.includes(role))

  if (REPORTS.length === 0) {
    content.innerHTML = UI.errorHtml('У вашей роли нет доступных аналитических отчётов')
    return
  }

  const MAINT_STATUS_META = {
    ok: { label: 'В норме', badge: 'text-bg-success', color: '#198754' },
    soon: { label: 'Скоро ТО', badge: 'text-bg-warning', color: '#f59e0b' },
    overdue: { label: 'Просрочено', badge: 'text-bg-danger', color: '#dc3545' },
    no_records: { label: 'Нет записей', badge: 'text-bg-secondary', color: '#6c757d' },
  }

  const defaultReportId =
    role === 'mechanic' && REPORTS.some((r) => r.id === 'maintenance-control')
      ? 'maintenance-control'
      : REPORTS[0].id

  const state = {
    reportId: defaultReportId,
    dateFrom: '',
    dateTo: '',
    limit: '25',
    status: '',
  }

  content.innerHTML = `
    <ul class="nav nav-pills flex-wrap gap-2 mb-3" id="reports-nav">
      ${REPORTS.map(
        (r) => `
          <li class="nav-item">
            <button class="nav-link ${r.id === state.reportId ? 'active' : ''}" data-rep="${r.id}">
              <i class="bi ${r.icon} me-1"></i>${UI.escape(r.label)}
            </button>
          </li>
        `
      ).join('')}
    </ul>

    <div class="panel-card mb-3">
      <form id="rep-filter-form" class="d-flex flex-wrap align-items-end justify-content-between gap-2">
        <div class="d-flex flex-wrap align-items-end gap-2">
          <div>
            <label class="form-label small fw-semibold mb-1" for="rep-date-from">Период с</label>
            <input type="date" class="form-control form-control-sm" id="rep-date-from" value="${UI.escape(state.dateFrom)}" />
          </div>
          <div>
            <label class="form-label small fw-semibold mb-1" for="rep-date-to">по</label>
            <input type="date" class="form-control form-control-sm" id="rep-date-to" value="${UI.escape(state.dateTo)}" />
          </div>
          <div id="rep-limit-wrap">
            <label class="form-label small fw-semibold mb-1" for="rep-limit">Топ записей</label>
            <select class="form-select form-select-sm" id="rep-limit" style="width: 110px">
              <option value="10">10</option>
              <option value="25" selected>25</option>
              <option value="50">50</option>
              <option value="100">100</option>
            </select>
          </div>
          <div id="rep-status-wrap" class="d-none">
            <label class="form-label small fw-semibold mb-1" for="rep-status">Статус ТО</label>
            <select class="form-select form-select-sm" id="rep-status" style="width: 155px">
              <option value="">Все статусы</option>
              <option value="overdue">Просрочено</option>
              <option value="soon">Скоро ТО</option>
              <option value="ok">В норме</option>
              <option value="no_records">Нет записей</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary btn-sm">
            <i class="bi bi-funnel me-1"></i>Сформировать
          </button>
          <button type="button" id="rep-reset-btn" class="btn btn-outline-secondary btn-sm">Сбросить</button>
        </div>

        <div class="d-flex flex-wrap align-items-center gap-2">
          <button type="button" id="rep-refresh-btn" class="btn btn-outline-secondary btn-sm" title="Пересчитать напрямую из PostgreSQL без кэша Redis">
            <i class="bi bi-arrow-clockwise me-1"></i>Без кэша
          </button>
          <button type="button" id="rep-csv-btn" class="btn btn-outline-success btn-sm">
            <i class="bi bi-filetype-csv me-1"></i>CSV
          </button>
          <button type="button" id="rep-pdf-btn" class="btn btn-outline-danger btn-sm">
            <i class="bi bi-file-earmark-pdf me-1"></i>PDF
          </button>
        </div>
      </form>
    </div>

    <div id="rep-body"></div>
  `

  function syncFilterVisibility() {
    const meta = REPORTS.find((r) => r.id === state.reportId)
    document.getElementById('rep-limit-wrap').classList.toggle('d-none', !meta?.hasLimit)
    document.getElementById('rep-status-wrap').classList.toggle('d-none', !meta?.hasStatus)
  }

  function buildParams(extra = {}) {
    const meta = REPORTS.find((r) => r.id === state.reportId)
    const params = {
      date_from: state.dateFrom,
      date_to: state.dateTo,
      ...extra,
    }
    if (meta?.hasLimit) params.limit = state.limit
    if (meta?.hasStatus && state.status) params.status = state.status
    return UI.buildQuery(params)
  }

  function destroyChart() {
    if (activeReportChart) {
      activeReportChart.destroy()
      activeReportChart = null
    }
  }

  function renderChartForReport(reportId, items) {
    destroyChart()
    const canvas = document.getElementById('report-chart-canvas')
    if (!canvas || items.length === 0) return

    if (reportId === 'client-revenue') {
      const top = items.slice(0, 12)
      activeReportChart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: top.map((r) => (r.client_name.length > 22 ? `${r.client_name.slice(0, 22)}…` : r.client_name)),
          datasets: [
            {
              label: 'Выручка (руб.)',
              data: top.map((r) => Number(r.total_revenue || 0)),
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
            y: { beginAtZero: true, ticks: { callback: (v) => `${Math.round(v / 1000)} тыс.` } },
          },
        },
      })
      return
    }

    if (reportId === 'fleet-utilization') {
      const top = items.slice(0, 15)
      activeReportChart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: top.map((r) => r.plate_number),
          datasets: [
            {
              label: 'Пробег по ПЛ (км)',
              data: top.map((r) => Number(r.waybill_distance_km || 0)),
              backgroundColor: 'rgba(14, 165, 233, 0.82)',
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true } },
        },
      })
      return
    }

    if (reportId === 'fuel-analysis') {
      const valid = items.filter((r) => r.actual_consumption_per_100km !== null).slice(0, 15)
      activeReportChart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: valid.map((r) => r.plate_number),
          datasets: [
            {
              label: 'Норма (л/100 км)',
              data: valid.map((r) => Number(r.base_fuel_consumption || 0)),
              backgroundColor: 'rgba(148, 163, 184, 0.75)',
              borderRadius: 4,
            },
            {
              label: 'Факт (л/100 км)',
              data: valid.map((r) => Number(r.actual_consumption_per_100km || 0)),
              backgroundColor: 'rgba(234, 88, 12, 0.82)',
              borderRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: { y: { beginAtZero: true } },
        },
      })
      return
    }

    if (reportId === 'maintenance-control') {
      const counts = { ok: 0, soon: 0, overdue: 0, no_records: 0 }
      items.forEach((r) => {
        if (counts[r.maintenance_status] !== undefined) counts[r.maintenance_status] += 1
      })
      const keys = Object.keys(counts)
      activeReportChart = new Chart(canvas, {
        type: 'doughnut',
        data: {
          labels: keys.map((k) => `${MAINT_STATUS_META[k].label} (${counts[k]})`),
          datasets: [
            {
              data: keys.map((k) => counts[k]),
              backgroundColor: keys.map((k) => MAINT_STATUS_META[k].color),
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
      return
    }

    if (reportId === 'driver-performance') {
      const top = items.slice(0, 15)
      activeReportChart = new Chart(canvas, {
        type: 'bar',
        data: {
          labels: top.map((r) => {
            const parts = r.full_name.split(' ')
            return parts.length >= 2 ? `${parts[0]} ${parts[1][0]}.` : r.full_name
          }),
          datasets: [
            {
              label: 'Выручка (руб.)',
              data: top.map((r) => Number(r.total_revenue || 0)),
              backgroundColor: 'rgba(16, 185, 129, 0.82)',
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            y: { beginAtZero: true, ticks: { callback: (v) => `${Math.round(v / 1000)} тыс.` } },
          },
        },
      })
    }
  }

  function buildSummaryAndTable(reportId, items) {
    if (reportId === 'client-revenue') {
      const rev = items.reduce((s, r) => s + Number(r.total_revenue || 0), 0)
      const trips = items.reduce((s, r) => s + Number(r.trips_count || 0), 0)
      const tons = items.reduce((s, r) => s + Number(r.total_weight_kg || 0), 0) / 1000
      return {
        chartTitle: 'Топ клиентов по выручке',
        kpis: [
          { label: 'Клиентов в отчёте', value: items.length },
          { label: 'Всего рейсов', value: UI.formatNumber(trips) },
          { label: 'Перевезено груза', value: `${UI.formatNumber(tons)} т` },
          { label: 'Итого выручка', value: UI.formatMoney(rev), accent: true },
        ],
        tableHtml: `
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
                (r) => `
              <tr>
                <td class="text-secondary">${r.client_id}</td>
                <td class="fw-medium">${UI.escape(r.client_name)}</td>
                <td class="text-end">${r.requests_count}</td>
                <td class="text-end">${r.trips_count}</td>
                <td class="text-end">${UI.formatNumber(r.total_weight_kg)}</td>
                <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_revenue)}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        `,
      }
    }

    if (reportId === 'fleet-utilization') {
      const trips = items.reduce((s, r) => s + Number(r.trips_count || 0), 0)
      const dist = items.reduce((s, r) => s + Number(r.waybill_distance_km || 0), 0)
      const rev = items.reduce((s, r) => s + Number(r.total_revenue || 0), 0)
      return {
        chartTitle: 'Пробег по путевым листам (топ-15 ТС)',
        kpis: [
          { label: 'Единиц техники', value: items.length },
          { label: 'Выполнено рейсов', value: UI.formatNumber(trips) },
          { label: 'Пробег по ПЛ', value: `${UI.formatNumber(dist)} км` },
          { label: 'Выручка парка', value: UI.formatMoney(rev), accent: true },
        ],
        tableHtml: `
          <thead>
            <tr>
              <th>Госномер</th>
              <th>Модель</th>
              <th class="text-end">Рейсов</th>
              <th class="text-end">Пробег по ПЛ</th>
              <th class="text-end">Текущий одометр</th>
              <th class="text-end">Выручка</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (r) => `
              <tr>
                <td><span class="badge text-bg-light border text-dark font-monospace">${UI.escape(r.plate_number)}</span></td>
                <td class="fw-medium">${UI.escape(r.model_name)}</td>
                <td class="text-end">${r.trips_count}</td>
                <td class="text-end fw-semibold">${UI.formatNumber(r.waybill_distance_km)} км</td>
                <td class="text-end text-secondary">${UI.formatNumber(r.current_mileage)} км</td>
                <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_revenue)}</td>
              </tr>
            `
              )
              .join('')}
          </tbody>
        `,
      }
    }

    if (reportId === 'fuel-analysis') {
      const liters = items.reduce((s, r) => s + Number(r.total_liters || 0), 0)
      const cost = items.reduce((s, r) => s + Number(r.total_fuel_cost || 0), 0)
      const dist = items.reduce((s, r) => s + Number(r.distance_km || 0), 0)
      const avgActual = dist > 0 ? (liters / dist) * 100 : 0
      return {
        chartTitle: 'Сравнение фактического расхода и базовой нормы (л/100 км)',
        kpis: [
          { label: 'Машин в анализе', value: items.length },
          { label: 'Заправлено топлива', value: `${UI.formatNumber(liters)} л` },
          { label: 'Средний расход парка', value: `${UI.formatNumber(avgActual)} л/100` },
          { label: 'Затраты на топливо', value: UI.formatMoney(cost), accent: true },
        ],
        tableHtml: `
          <thead>
            <tr>
              <th>Госномер</th>
              <th>Модель</th>
              <th class="text-end">Пробег</th>
              <th class="text-end">Заправлено</th>
              <th class="text-end">Норма</th>
              <th class="text-end">Факт</th>
              <th class="text-end">Отклонение</th>
              <th class="text-end">Сумма</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((r) => {
                const dev = r.deviation_per_100km !== null ? Number(r.deviation_per_100km) : null
                const devBadge =
                  dev === null
                    ? '—'
                    : `<span class="badge ${dev > 2 ? 'text-bg-danger' : dev < -2 ? 'text-bg-success' : 'text-bg-light border text-dark'}">${dev >= 0 ? '+' : ''}${UI.formatNumber(dev)}</span>`
                return `
                  <tr>
                    <td><span class="badge text-bg-light border text-dark font-monospace">${UI.escape(r.plate_number)}</span></td>
                    <td class="fw-medium">${UI.escape(r.model_name)}</td>
                    <td class="text-end text-nowrap">${UI.formatNumber(r.distance_km)} км</td>
                    <td class="text-end text-nowrap">${UI.formatNumber(r.total_liters)} л</td>
                    <td class="text-end text-secondary">${UI.formatNumber(r.base_fuel_consumption)}</td>
                    <td class="text-end fw-semibold">${r.actual_consumption_per_100km !== null ? UI.formatNumber(r.actual_consumption_per_100km) : '—'}</td>
                    <td class="text-end">${devBadge}</td>
                    <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_fuel_cost)}</td>
                  </tr>
                `
              })
              .join('')}
          </tbody>
        `,
      }
    }

    if (reportId === 'maintenance-control') {
      const overdue = items.filter((r) => r.maintenance_status === 'overdue').length
      const soon = items.filter((r) => r.maintenance_status === 'soon').length
      const cost = items.reduce((s, r) => s + Number(r.total_maintenance_cost || 0), 0)
      return {
        chartTitle: 'Распределение автопарка по статусу ТО',
        kpis: [
          { label: 'Проверено ТС', value: items.length },
          { label: 'Просрочено ТО', value: overdue },
          { label: 'Скоро ТО', value: soon },
          { label: 'Затраты на ТО', value: UI.formatMoney(cost), accent: true },
        ],
        tableHtml: `
          <thead>
            <tr>
              <th>Госномер</th>
              <th>Модель</th>
              <th>Статус</th>
              <th>Последнее ТО</th>
              <th class="text-end">С последнего ТО</th>
              <th class="text-end">Регламент</th>
              <th class="text-end">Записей</th>
              <th class="text-end">Затраты</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((r) => {
                const sm = MAINT_STATUS_META[r.maintenance_status] || { label: r.maintenance_status, badge: 'text-bg-light' }
                return `
                  <tr>
                    <td><span class="badge text-bg-light border text-dark font-monospace">${UI.escape(r.plate_number)}</span></td>
                    <td class="fw-medium">${UI.escape(r.model_name)}</td>
                    <td><span class="badge ${sm.badge}">${sm.label}</span></td>
                    <td class="small text-nowrap">
                      ${r.last_service_date ? `${UI.formatDate(r.last_service_date)} (${UI.formatNumber(r.last_service_mileage)} км)` : '<span class="text-secondary">—</span>'}
                    </td>
                    <td class="text-end small text-nowrap">
                      ${r.km_since_service !== null ? `${UI.formatNumber(r.km_since_service)} км / ${r.days_since_service} дн.` : '—'}
                    </td>
                    <td class="text-end small text-secondary text-nowrap">
                      ${UI.formatNumber(r.service_interval_km)} км / ${r.service_interval_days} дн.
                    </td>
                    <td class="text-end">${r.records_count}</td>
                    <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_maintenance_cost)}</td>
                  </tr>
                `
              })
              .join('')}
          </tbody>
        `,
      }
    }

    const trips = items.reduce((s, r) => s + Number(r.trips_count || 0), 0)
    const dist = items.reduce((s, r) => s + Number(r.total_distance_km || 0), 0)
    const rev = items.reduce((s, r) => s + Number(r.total_revenue || 0), 0)
    return {
      chartTitle: 'Выручка по водителям (топ-15)',
      kpis: [
        { label: 'Водителей в отчёте', value: items.length },
        { label: 'Выполнено рейсов', value: UI.formatNumber(trips) },
        { label: 'Общая дистанция', value: `${UI.formatNumber(dist)} км` },
        { label: 'Итого выручка', value: UI.formatMoney(rev), accent: true },
      ],
      tableHtml: `
        <thead>
          <tr>
            <th>ID</th>
            <th>ФИО водителя</th>
            <th class="text-end">Стаж</th>
            <th class="text-end">Рейсов</th>
            <th class="text-end">Дистанция</th>
            <th class="text-end">Средний чек</th>
            <th class="text-end">Выручка</th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map(
              (r) => `
            <tr>
              <td class="text-secondary">${r.driver_id}</td>
              <td class="fw-medium">${UI.escape(r.full_name)}</td>
              <td class="text-end">${r.experience_years} л.</td>
              <td class="text-end">${r.trips_count}</td>
              <td class="text-end text-nowrap">${UI.formatNumber(r.total_distance_km)} км</td>
              <td class="text-end text-nowrap">${UI.formatMoney(r.avg_trip_cost)}</td>
              <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_revenue)}</td>
            </tr>
          `
            )
            .join('')}
        </tbody>
      `,
    }
  }

  async function loadReport(forceRefresh = false) {
    const body = document.getElementById('rep-body')
    destroyChart()
    body.innerHTML = UI.loadingHtml('Формирование отчёта...')

    try {
      const qs = buildParams({ refresh: forceRefresh })
      const data = await Api.request(`/api/reports/${state.reportId}${qs}`)
      const items = data.items || []
      const { chartTitle, kpis, tableHtml } = buildSummaryAndTable(state.reportId, items)

      const cacheBadge = data.cached
        ? '<span class="badge text-bg-info"><i class="bi bi-lightning-fill me-1"></i>Из кэша Redis</span>'
        : '<span class="badge text-bg-secondary"><i class="bi bi-database me-1"></i>Свежий расчёт PostgreSQL</span>'

      body.innerHTML = `
        <div class="row g-3 mb-4">
          ${kpis
            .map(
              (k) => `
            <div class="col-md-3">
              <div class="kpi-card">
                <div class="kpi-label">${UI.escape(k.label)}</div>
                <div class="kpi-value ${k.accent ? 'text-primary' : ''}">${k.value}</div>
              </div>
            </div>
          `
            )
            .join('')}
        </div>

        <div class="panel-card mb-4">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
            <div class="d-flex align-items-center gap-2">
              <h3 class="h6 fw-bold mb-0">${UI.escape(chartTitle)}</h3>
              ${cacheBadge}
            </div>
            <div class="small text-secondary">Сформировано: ${UI.formatDateTime(data.generated_at)}</div>
          </div>
          ${
            items.length === 0
              ? '<div class="text-secondary text-center py-4">Нет данных за выбранный период</div>'
              : '<div style="height: 290px"><canvas id="report-chart-canvas"></canvas></div>'
          }
        </div>

        <div class="panel-card">
          <h3 class="h6 fw-bold mb-3">Таблица данных (${items.length})</h3>
          ${
            items.length === 0
              ? '<div class="text-secondary text-center py-4">Записи отсутствуют</div>'
              : `<div class="table-responsive"><table class="table table-hover align-middle mb-0">${tableHtml}</table></div>`
          }
        </div>
      `

      renderChartForReport(state.reportId, items)
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  content.querySelectorAll('#reports-nav .nav-link').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.reportId = btn.dataset.rep
      content.querySelectorAll('#reports-nav .nav-link').forEach((b) =>
        b.classList.toggle('active', b === btn)
      )
      syncFilterVisibility()
      loadReport(false)
    })
  })

  document.getElementById('rep-filter-form').addEventListener('submit', (e) => {
    e.preventDefault()
    state.dateFrom = document.getElementById('rep-date-from').value
    state.dateTo = document.getElementById('rep-date-to').value
    state.limit = document.getElementById('rep-limit').value
    state.status = document.getElementById('rep-status').value
    loadReport(false)
  })

  document.getElementById('rep-reset-btn').addEventListener('click', () => {
    state.dateFrom = ''
    state.dateTo = ''
    state.limit = '25'
    state.status = ''
    document.getElementById('rep-date-from').value = ''
    document.getElementById('rep-date-to').value = ''
    document.getElementById('rep-limit').value = '25'
    document.getElementById('rep-status').value = ''
    loadReport(false)
  })

  document.getElementById('rep-refresh-btn').addEventListener('click', () => loadReport(true))

  document.getElementById('rep-csv-btn').addEventListener('click', async () => {
    try {
      const qs = buildParams({ format: 'csv' })
      await Api.downloadFile(`/api/reports/${state.reportId}/export${qs}`, `${state.reportId}.csv`)
      UI.toast('CSV-файл скачан')
    } catch (err) {
      UI.toast(err.message, 'danger')
    }
  })

  document.getElementById('rep-pdf-btn').addEventListener('click', async () => {
    try {
      const qs = buildParams({ format: 'pdf' })
      await Api.downloadFile(`/api/reports/${state.reportId}/export${qs}`, `${state.reportId}.pdf`)
      UI.toast('PDF-отчёт скачан')
    } catch (err) {
      UI.toast(err.message, 'danger')
    }
  })

  syncFilterVisibility()
  loadReport(false)
}

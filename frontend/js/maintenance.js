window.Pages = window.Pages || {}

window.Pages.maintenance = async function renderMaintenancePage() {
  const content = document.getElementById('page-content')
  const canEdit = ['admin', 'mechanic'].includes(Api.getUser()?.role)

  const SERVICE_TEMPLATES = [
    { label: 'ТО-1 (масло ДВС, фильтры, смазка)', desc: 'ТО-1: замена моторного масла, масляного и воздушного фильтров, смазка узлов', cost: 24500 },
    { label: 'ТО-2 (комплексное обслуживание)', desc: 'ТО-2: комплексное обслуживание, замена всех фильтров, проверка КПП и рулевого управления', cost: 42000 },
    { label: 'Сезонное ТО (жидкости, АКБ)', desc: 'Сезонное ТО: замена технических жидкостей, проверка АКБ и системы охлаждения', cost: 21000 },
    { label: 'Тормозная система (колодки, диски)', desc: 'Замена тормозных колодок и диагностика тормозной системы', cost: 31000 },
    { label: 'Ходовая часть и развал-схождение', desc: 'Регулировка углов установки колёс и диагностика ходовой части', cost: 14500 },
  ]

  const STATUS_META = {
    overdue: { label: 'Просрочено', badge: 'text-bg-danger' },
    soon: { label: 'Скоро ТО', badge: 'text-bg-warning' },
    ok: { label: 'В норме', badge: 'text-bg-success' },
    no_records: { label: 'Нет записей', badge: 'text-bg-secondary' },
  }

  const state = {
    tab: 'control',
    vehicles: [],
    vehicleMap: new Map(),
    vehicleObjMap: new Map(),
    activeTrips: [],
    routeMap: new Map(),
    controlStatus: '',
    sVehicleId: '',
    sQuery: '',
    sPage: 1,
    fVehicleId: '',
    fTripId: '',
    fPage: 1,
    pageSize: 15,
  }

  content.innerHTML = `
    <ul class="nav nav-tabs mb-3" id="maint-tabs">
      <li class="nav-item">
        <button class="nav-link active" data-tab="control">
          <i class="bi bi-shield-exclamation me-1"></i>Контроль регламента ТО
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="service">
          <i class="bi bi-wrench-adjustable me-1"></i>Журнал ТО
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="fuelings">
          <i class="bi bi-fuel-pump me-1"></i>Заправки
        </button>
      </li>
    </ul>
    <div id="maint-tab-body"></div>
  `

  content.querySelectorAll('#maint-tabs .nav-link').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.tab = btn.dataset.tab
      content.querySelectorAll('#maint-tabs .nav-link').forEach((b) =>
        b.classList.toggle('active', b === btn)
      )
      renderActiveTab()
    })
  })

  async function loadRefs() {
    const [vehRes, tripsRes, routesRes] = await Promise.allSettled([
      Api.request('/api/fleet/vehicles?page=1&page_size=100'),
      Api.request('/api/trips?only_active=true&page=1&page_size=100'),
      Api.request('/api/routes?page=1&page_size=100'),
    ])

    state.vehicles = vehRes.status === 'fulfilled' ? vehRes.value.items || [] : []
    state.vehicleObjMap = new Map(state.vehicles.map((v) => [v.id, v]))
    state.vehicleMap = new Map(
      state.vehicles.map((v) => [
        v.id,
        `${v.plate_number}${v.model ? ` (${v.model.model_name})` : ''}`,
      ])
    )
    state.activeTrips = tripsRes.status === 'fulfilled' ? tripsRes.value.items || [] : []
    state.routeMap = new Map(
      (routesRes.status === 'fulfilled' ? routesRes.value.items || [] : []).map((r) => [r.id, r.name])
    )
  }

  function vehicleLabel(id) {
    return state.vehicleMap.get(id) || `ТС #${id}`
  }

  function getModalHandles(sizeClass = 'modal-lg') {
    const modalEl = document.getElementById('app-modal')
    modalEl.querySelector('.modal-dialog').className = `modal-dialog modal-dialog-centered ${sizeClass}`
    return {
      contentEl: modalEl.querySelector('.modal-content'),
      modal: bootstrap.Modal.getOrCreateInstance(modalEl),
    }
  }

  // =========================================================================
  // УМНАЯ МОДАЛКА ПРОВЕДЕНИЯ ТО (шаблоны + автопробег выбранной машины)
  // =========================================================================
  function openSmartMaintenanceModal(presetVehicleId = null, onDone = null) {
    const { contentEl, modal } = getModalHandles('')
    const firstVeh = presetVehicleId
      ? state.vehicleObjMap.get(presetVehicleId)
      : state.vehicles[0]

    contentEl.innerHTML = `
      <form id="sm-maint-form">
        <div class="modal-header">
          <h5 class="modal-title fw-bold">Оформить техническое обслуживание</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <div id="sm-err" class="alert alert-danger py-2 small d-none"></div>
          <div class="row g-3">
            <div class="col-12">
              <label class="form-label small fw-semibold">Транспортное средство *</label>
              <select class="form-select" id="sm-veh" required>
                ${state.vehicles
                  .map(
                    (v) =>
                      `<option value="${v.id}" ${firstVeh && v.id === firstVeh.id ? 'selected' : ''}>${UI.escape(vehicleLabel(v.id))} — ${UI.formatNumber(v.mileage)} км</option>`
                  )
                  .join('')}
              </select>
            </div>
            <div class="col-12">
              <label class="form-label small fw-semibold">Быстрый шаблон работ</label>
              <select class="form-select form-select-sm" id="sm-tpl">
                <option value="">— Выберите типовой регламент (необязательно) —</option>
                ${SERVICE_TEMPLATES.map((t, idx) => `<option value="${idx}">${UI.escape(t.label)} (~${UI.formatMoney(t.cost)})</option>`).join('')}
              </select>
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Дата обслуживания *</label>
              <input type="date" class="form-control" id="sm-date" value="${UI.todayInput()}" required />
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Пробег на момент ТО (км) *</label>
              <input type="number" class="form-control" id="sm-odo" min="0" value="${firstVeh ? firstVeh.mileage : 0}" required />
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Стоимость работ (₽) *</label>
              <input type="number" step="0.01" min="0" class="form-control" id="sm-cost" placeholder="24500" required />
            </div>
            <div class="col-12">
              <label class="form-label small fw-semibold">Описание выполненных работ *</label>
              <textarea class="form-control" id="sm-desc" rows="3" required placeholder="Укажите перечень работ..."></textarea>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Отмена</button>
          <button type="submit" id="sm-submit" class="btn btn-primary">
            <i class="bi bi-wrench-adjustable me-1"></i>Сохранить ТО
          </button>
        </div>
      </form>
    `
    modal.show()

    const vehSel = document.getElementById('sm-veh')
    const odoEl = document.getElementById('sm-odo')
    const tplSel = document.getElementById('sm-tpl')
    const costEl = document.getElementById('sm-cost')
    const descEl = document.getElementById('sm-desc')

    vehSel.addEventListener('change', () => {
      const v = state.vehicleObjMap.get(Number(vehSel.value))
      if (v) odoEl.value = v.mileage
    })

    tplSel.addEventListener('change', () => {
      if (tplSel.value === '') return
      const tpl = SERVICE_TEMPLATES[Number(tplSel.value)]
      if (tpl) {
        descEl.value = tpl.desc
        costEl.value = tpl.cost
      }
    })

    document.getElementById('sm-maint-form').addEventListener('submit', async (e) => {
      e.preventDefault()
      const errBox = document.getElementById('sm-err')
      const submitBtn = document.getElementById('sm-submit')
      errBox.classList.add('d-none')
      submitBtn.disabled = true
      try {
        await Api.request('/api/fleet/maintenance', {
          method: 'POST',
          body: JSON.stringify({
            vehicle_id: Number(vehSel.value),
            service_date: document.getElementById('sm-date').value,
            mileage_at_service: Number(odoEl.value),
            cost: Number(costEl.value),
            description: descEl.value.trim(),
          }),
        })
        modal.hide()
        UI.toast('Запись о ТО сохранена, статус регламента обновлён')
        await loadRefs()
        if (onDone) onDone()
      } catch (err) {
        errBox.textContent = err.message
        errBox.classList.remove('d-none')
        submitBtn.disabled = false
      }
    })
  }

  // =========================================================================
  // УМНАЯ МОДАЛКА ЗАПРАВКИ (выбор активного рейса -> автовыбор ТС и пробега)
  // =========================================================================
  function openSmartFuelingModal(onDone = null) {
    const { contentEl, modal } = getModalHandles('modal-lg')
    const defaultTrip = state.activeTrips[0] || null
    const defaultVeh = defaultTrip
      ? state.vehicleObjMap.get(defaultTrip.vehicle_id)
      : state.vehicles[0]

    contentEl.innerHTML = `
      <form id="sf-fuel-form">
        <div class="modal-header">
          <div>
            <h5 class="modal-title fw-bold">Регистрация заправки</h5>
            <div class="small text-secondary">Выберите активный рейс — автомобиль и пробег подставятся автоматически</div>
          </div>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <div id="sf-err" class="alert alert-danger py-2 small d-none"></div>
          <div class="row g-3">
            <div class="col-12">
              <label class="form-label small fw-semibold">Активный рейс (автоподстановка ТС)</label>
              <select class="form-select" id="sf-trip">
                <option value="">— Вне рейса (выбрать автомобиль вручную) —</option>
                ${state.activeTrips
                  .map((t) => {
                    const vLabel = vehicleLabel(t.vehicle_id)
                    const rLabel = state.routeMap.get(t.route_id) || `Маршрут #${t.route_id}`
                    return `<option value="${t.id}" ${defaultTrip && t.id === defaultTrip.id ? 'selected' : ''}>Рейс #${t.id} · ${UI.escape(vLabel)} · ${UI.escape(rLabel)}</option>`
                  })
                  .join('')}
              </select>
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Транспортное средство *</label>
              <select class="form-select" id="sf-veh" required>
                ${state.vehicles
                  .map(
                    (v) =>
                      `<option value="${v.id}" ${defaultVeh && v.id === defaultVeh.id ? 'selected' : ''}>${UI.escape(vehicleLabel(v.id))}</option>`
                  )
                  .join('')}
              </select>
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Дата и время заправки *</label>
              <input type="datetime-local" class="form-control" id="sf-date" value="${UI.nowDateTimeInput()}" required />
            </div>
            <div class="col-md-4">
              <label class="form-label small fw-semibold">Одометр (км) *</label>
              <input type="number" class="form-control" id="sf-odo" min="0" value="${defaultVeh ? defaultVeh.mileage : 0}" required />
            </div>
            <div class="col-md-3">
              <label class="form-label small fw-semibold">Объём (л) *</label>
              <input type="number" step="0.01" min="0.01" class="form-control" id="sf-liters" placeholder="350" required />
            </div>
            <div class="col-md-2">
              <label class="form-label small fw-semibold">₽ / литр</label>
              <input type="number" step="0.01" min="1" class="form-control" id="sf-price" value="66.50" />
            </div>
            <div class="col-md-3">
              <label class="form-label small fw-semibold">Итого (₽) *</label>
              <input type="number" step="0.01" min="0" class="form-control" id="sf-sum" required />
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Отмена</button>
          <button type="submit" id="sf-submit" class="btn btn-primary">
            <i class="bi bi-fuel-pump me-1"></i>Сохранить заправку
          </button>
        </div>
      </form>
    `
    modal.show()

    const tripSel = document.getElementById('sf-trip')
    const vehSel = document.getElementById('sf-veh')
    const odoEl = document.getElementById('sf-odo')
    const litersEl = document.getElementById('sf-liters')
    const priceEl = document.getElementById('sf-price')
    const sumEl = document.getElementById('sf-sum')
    const tripsById = new Map(state.activeTrips.map((t) => [String(t.id), t]))

    function syncFromTrip() {
      const trip = tripsById.get(tripSel.value)
      if (trip) {
        vehSel.value = String(trip.vehicle_id)
        vehSel.disabled = true
        const v = state.vehicleObjMap.get(trip.vehicle_id)
        if (v) odoEl.value = v.mileage
      } else {
        vehSel.disabled = false
        const v = state.vehicleObjMap.get(Number(vehSel.value))
        if (v) odoEl.value = v.mileage
      }
    }

    function syncSum() {
      const l = Number(litersEl.value)
      const p = Number(priceEl.value)
      if (l > 0 && p > 0) sumEl.value = (l * p).toFixed(2)
    }

    tripSel.addEventListener('change', syncFromTrip)
    vehSel.addEventListener('change', () => {
      const v = state.vehicleObjMap.get(Number(vehSel.value))
      if (v) odoEl.value = v.mileage
    })
    litersEl.addEventListener('input', syncSum)
    priceEl.addEventListener('input', syncSum)
    syncFromTrip()

    document.getElementById('sf-fuel-form').addEventListener('submit', async (e) => {
      e.preventDefault()
      const errBox = document.getElementById('sf-err')
      const submitBtn = document.getElementById('sf-submit')
      errBox.classList.add('d-none')
      submitBtn.disabled = true
      try {
        await Api.request('/api/fleet/fuelings', {
          method: 'POST',
          body: JSON.stringify({
            vehicle_id: Number(vehSel.value),
            trip_id: tripSel.value ? Number(tripSel.value) : null,
            fueling_date: document.getElementById('sf-date').value,
            odometer_km: Number(odoEl.value),
            volume_liters: Number(litersEl.value),
            total_sum: Number(sumEl.value),
          }),
        })
        modal.hide()
        UI.toast('Заправка зарегистрирована')
        await loadRefs()
        if (onDone) onDone()
      } catch (err) {
        errBox.textContent = err.message
        errBox.classList.remove('d-none')
        submitBtn.disabled = false
      }
    })
  }

  // =========================================================================
  // ВКЛАДКА 1: КОНТРОЛЬ РЕГЛАМЕНТА ТО (с кнопкой «Провести ТО»)
  // =========================================================================
  async function renderControlTab() {
    const body = document.getElementById('maint-tab-body')
    body.innerHTML = UI.loadingHtml('Проверка сроков и пробега до ТО по всему парку...')

    try {
      const qs = UI.buildQuery({ status: state.controlStatus, refresh: 'true' })
      const data = await Api.request(`/api/reports/maintenance-control${qs}`)
      const items = data.items || []
      const overdue = items.filter((r) => r.maintenance_status === 'overdue').length
      const soon = items.filter((r) => r.maintenance_status === 'soon').length
      const ok = items.filter((r) => r.maintenance_status === 'ok').length

      body.innerHTML = `
        <div class="row g-3 mb-3">
          <div class="col-md-4">
            <div class="kpi-card">
              <div class="kpi-label">Требуют срочного ТО</div>
              <div class="kpi-value text-danger">${overdue}</div>
            </div>
          </div>
          <div class="col-md-4">
            <div class="kpi-card">
              <div class="kpi-label">Приближается регламент ТО</div>
              <div class="kpi-value text-warning">${soon}</div>
            </div>
          </div>
          <div class="col-md-4">
            <div class="kpi-card">
              <div class="kpi-label">В норме</div>
              <div class="kpi-value text-success">${ok}</div>
            </div>
          </div>
        </div>

        <div class="panel-card">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
            <div class="btn-group btn-group-sm" id="mc-status-filters">
              <button class="btn ${state.controlStatus === '' ? 'btn-primary' : 'btn-outline-secondary'}" data-st="">Все (${items.length})</button>
              <button class="btn ${state.controlStatus === 'overdue' ? 'btn-danger' : 'btn-outline-danger'}" data-st="overdue">Просрочено</button>
              <button class="btn ${state.controlStatus === 'soon' ? 'btn-warning' : 'btn-outline-warning'}" data-st="soon">Скоро ТО</button>
              <button class="btn ${state.controlStatus === 'ok' ? 'btn-success' : 'btn-outline-success'}" data-st="ok">В норме</button>
            </div>
            ${
              canEdit
                ? `<button id="btn-mc-add-maint" class="btn btn-primary btn-sm">
                     <i class="bi bi-plus-lg me-1"></i>Оформить ТО
                   </button>`
                : ''
            }
          </div>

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
                  ${canEdit ? '<th class="text-end">Действие</th>' : ''}
                </tr>
              </thead>
              <tbody>
                ${items
                  .map((r) => {
                    const sm = STATUS_META[r.maintenance_status] || { label: r.maintenance_status, badge: 'text-bg-light' }
                    const urgent = ['overdue', 'soon', 'no_records'].includes(r.maintenance_status)
                    return `
                      <tr>
                        <td><span class="badge text-bg-light border text-dark font-monospace">${UI.escape(r.plate_number)}</span></td>
                        <td class="fw-medium">${UI.escape(r.model_name)}</td>
                        <td><span class="badge ${sm.badge}">${sm.label}</span></td>
                        <td class="small text-nowrap">
                          ${r.last_service_date ? `${UI.formatDate(r.last_service_date)} (${UI.formatNumber(r.last_service_mileage)} км)` : '<span class="text-secondary">—</span>'}
                        </td>
                        <td class="text-end small text-nowrap">
                          ${r.km_since_service !== null ? `<strong>${UI.formatNumber(r.km_since_service)} км</strong> / ${r.days_since_service} дн.` : '—'}
                        </td>
                        <td class="text-end small text-secondary text-nowrap">
                          ${UI.formatNumber(r.service_interval_km)} км / ${r.service_interval_days} дн.
                        </td>
                        ${
                          canEdit
                            ? `<td class="text-end text-nowrap">
                                 <button class="btn btn-sm ${urgent ? 'btn-primary' : 'btn-outline-secondary'}" data-do-maint="${r.vehicle_id}">
                                   <i class="bi bi-wrench-adjustable me-1"></i>Провести ТО
                                 </button>
                               </td>`
                            : ''
                        }
                      </tr>
                    `
                  })
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>
      `

      body.querySelectorAll('#mc-status-filters button').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.controlStatus = btn.dataset.st
          renderControlTab()
        })
      })

      if (canEdit) {
        document.getElementById('btn-mc-add-maint').addEventListener('click', () => {
          openSmartMaintenanceModal(null, renderControlTab)
        })
        body.querySelectorAll('[data-do-maint]').forEach((btn) => {
          btn.addEventListener('click', () => {
            openSmartMaintenanceModal(Number(btn.dataset.doMaint), renderControlTab)
          })
        })
      }
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  // =========================================================================
  // ВКЛАДКА 2: ЖУРНАЛ ТО
  // =========================================================================
  function renderServiceTab() {
    const body = document.getElementById('maint-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="s-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <select class="form-select form-select-sm" style="width: 240px" id="s-filter-vehicle">
              <option value="">Все ТС</option>
              ${state.vehicles
                .map(
                  (v) =>
                    `<option value="${v.id}" ${String(v.id) === String(state.sVehicleId) ? 'selected' : ''}>${UI.escape(vehicleLabel(v.id))}</option>`
                )
                .join('')}
            </select>
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 220px"
              id="s-search-q"
              placeholder="Поиск по описанию работ..."
              value="${UI.escape(state.sQuery)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-service" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить запись ТО
                 </button>`
              : ''
          }
        </div>
        <div id="s-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('s-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.sVehicleId = document.getElementById('s-filter-vehicle').value
      state.sQuery = document.getElementById('s-search-q').value.trim()
      state.sPage = 1
      loadServiceTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-service').addEventListener('click', () => {
        openSmartMaintenanceModal(state.sVehicleId ? Number(state.sVehicleId) : null, loadServiceTable)
      })
    }

    loadServiceTable()
  }

  async function loadServiceTable() {
    const wrap = document.getElementById('s-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        vehicle_id: state.sVehicleId,
        q: state.sQuery,
        page: state.sPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/fleet/maintenance${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Записи о техобслуживании не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Транспорт</th>
                <th>Дата ТО</th>
                <th class="text-end">Пробег</th>
                <th>Описание работ</th>
                <th class="text-end">Стоимость</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (r) => `
                <tr>
                  <td class="text-secondary">${r.id}</td>
                  <td class="fw-medium text-nowrap">${UI.escape(vehicleLabel(r.vehicle_id))}</td>
                  <td class="text-nowrap">${UI.formatDate(r.service_date)}</td>
                  <td class="text-end text-nowrap">${UI.formatNumber(r.mileage_at_service)} км</td>
                  <td>${UI.escape(r.description)}</td>
                  <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.cost)}</td>
                  ${
                    canEdit
                      ? `<td class="text-end text-nowrap">
                           <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${r.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${r.id}" title="Удалить">
                             <i class="bi bi-trash"></i>
                           </button>
                         </td>`
                      : ''
                  }
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      `

      wrap.appendChild(
        UI.renderPagination({
          total: data.total,
          page: data.page,
          pageSize: data.page_size,
          onChange: (nextPage) => {
            state.sPage = nextPage
            loadServiceTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать ТО #${item.id} (${vehicleLabel(item.vehicle_id)})`,
              values: item,
              fields: [
                { name: 'service_date', label: 'Дата обслуживания', type: 'date', required: true, col: 'col-md-6' },
                { name: 'mileage_at_service', label: 'Пробег (км)', type: 'number', required: true, min: 0, col: 'col-md-6' },
                { name: 'cost', label: 'Стоимость (руб.)', type: 'number', required: true, min: 0, step: '0.01', col: 'col-md-6' },
                { name: 'description', label: 'Описание работ', type: 'textarea', required: true, rows: 3 },
              ],
              onSubmit: async (payload) => {
                await Api.request(`/api/fleet/maintenance/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Запись о ТО обновлена')
                loadServiceTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить запись ТО #${item.id}?`)) return
            try {
              await Api.request(`/api/fleet/maintenance/${item.id}`, { method: 'DELETE' })
              UI.toast('Запись о ТО удалена', 'warning')
              loadServiceTable()
            } catch (err) {
              UI.toast(err.message, 'danger')
            }
          })
        })
      }
    } catch (err) {
      wrap.innerHTML = UI.errorHtml(err.message)
    }
  }

  // =========================================================================
  // ВКЛАДКА 3: ЗАПРАВКИ
  // =========================================================================
  function renderFuelingsTab() {
    const body = document.getElementById('maint-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="f-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <select class="form-select form-select-sm" style="width: 240px" id="f-filter-vehicle">
              <option value="">Все ТС</option>
              ${state.vehicles
                .map(
                  (v) =>
                    `<option value="${v.id}" ${String(v.id) === String(state.fVehicleId) ? 'selected' : ''}>${UI.escape(vehicleLabel(v.id))}</option>`
                )
                .join('')}
            </select>
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 150px"
              id="f-filter-trip"
              min="1"
              placeholder="ID рейса..."
              value="${UI.escape(state.fTripId)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-fueling" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Зарегистрировать заправку
                 </button>`
              : ''
          }
        </div>
        <div id="f-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('f-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.fVehicleId = document.getElementById('f-filter-vehicle').value
      state.fTripId = document.getElementById('f-filter-trip').value.trim()
      state.fPage = 1
      loadFuelingsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-fueling').addEventListener('click', () => {
        openSmartFuelingModal(loadFuelingsTable)
      })
    }

    loadFuelingsTable()
  }

  async function loadFuelingsTable() {
    const wrap = document.getElementById('f-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        vehicle_id: state.fVehicleId,
        trip_id: state.fTripId,
        page: state.fPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/fleet/fuelings${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Записи о заправках не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Транспорт</th>
                <th>Рейс</th>
                <th>Дата и время</th>
                <th class="text-end">Одометр</th>
                <th class="text-end">Объём</th>
                <th class="text-end">Сумма</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (r) => `
                <tr>
                  <td class="text-secondary">${r.id}</td>
                  <td class="fw-medium text-nowrap">${UI.escape(vehicleLabel(r.vehicle_id))}</td>
                  <td>${r.trip_id ? `<span class="badge text-bg-light border text-dark">Рейс #${r.trip_id}</span>` : '<span class="text-secondary">—</span>'}</td>
                  <td class="text-nowrap">${UI.formatDateTime(r.fueling_date)}</td>
                  <td class="text-end text-nowrap">${UI.formatNumber(r.odometer_km)} км</td>
                  <td class="text-end text-nowrap">${UI.formatNumber(r.volume_liters)} л</td>
                  <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(r.total_sum)}</td>
                  ${
                    canEdit
                      ? `<td class="text-end text-nowrap">
                           <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${r.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${r.id}" title="Удалить">
                             <i class="bi bi-trash"></i>
                           </button>
                         </td>`
                      : ''
                  }
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      `

      wrap.appendChild(
        UI.renderPagination({
          total: data.total,
          page: data.page,
          pageSize: data.page_size,
          onChange: (nextPage) => {
            state.fPage = nextPage
            loadFuelingsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать заправку #${item.id} (${vehicleLabel(item.vehicle_id)})`,
              size: 'modal-lg',
              values: item,
              fields: [
                { name: 'fueling_date', label: 'Дата и время', type: 'datetime-local', required: true, col: 'col-md-6' },
                { name: 'trip_id', label: 'ID рейса', type: 'number', min: 1, col: 'col-md-6' },
                { name: 'odometer_km', label: 'Одометр (км)', type: 'number', required: true, min: 0, col: 'col-md-4' },
                { name: 'volume_liters', label: 'Объём (л)', type: 'number', required: true, min: 0.01, step: '0.01', col: 'col-md-4' },
                { name: 'total_sum', label: 'Сумма (руб.)', type: 'number', required: true, min: 0, step: '0.01', col: 'col-md-4' },
              ],
              onSubmit: async (payload) => {
                await Api.request(`/api/fleet/fuelings/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Заправка обновлена')
                loadFuelingsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить запись о заправке #${item.id}?`)) return
            try {
              await Api.request(`/api/fleet/fuelings/${item.id}`, { method: 'DELETE' })
              UI.toast('Заправка удалена', 'warning')
              loadFuelingsTable()
            } catch (err) {
              UI.toast(err.message, 'danger')
            }
          })
        })
      }
    } catch (err) {
      wrap.innerHTML = UI.errorHtml(err.message)
    }
  }

  function renderActiveTab() {
    if (state.tab === 'control') renderControlTab()
    else if (state.tab === 'service') renderServiceTab()
    else renderFuelingsTab()
  }

  try {
    await loadRefs()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

window.Pages = window.Pages || {}

window.Pages.trips = async function renderTripsPage() {
  const content = document.getElementById('page-content')
  const role = Api.getUser()?.role
  const canEdit = ['admin', 'dispatcher'].includes(role)
  const canFuel = ['admin', 'mechanic'].includes(role)

  const STATUS_META = {
    new: { label: 'Новая', badge: 'text-bg-primary' },
    confirmed: { label: 'Подтверждена', badge: 'text-bg-info' },
    in_progress: { label: 'В пути', badge: 'text-bg-warning' },
    completed: { label: 'Завершена', badge: 'text-bg-success' },
    cancelled: { label: 'Отменена', badge: 'text-bg-secondary' },
  }

  const STATUS_OPTIONS = Object.entries(STATUS_META).map(([value, m]) => ({
    value,
    label: m.label,
  }))

  const MAINT_TAG = {
    ok: '',
    soon: ' [Скоро ТО]',
    overdue: ' [ТО ПРОСРОЧЕНО!]',
    no_records: ' [Нет ТО]',
  }

  const state = {
    tab: 'requests',
    refs: {
      clients: [],
      vehicles: [],
      drivers: [],
      routes: [],
      tariffs: [],
    },
    maps: {
      vehicles: new Map(),
      vehiclesObj: new Map(),
      drivers: new Map(),
      routes: new Map(),
      tariffs: new Map(),
    },
    reqClientId: '',
    reqStatus: '',
    reqPage: 1,
    tReqId: '',
    tVehicleId: '',
    tDriverId: '',
    tOnlyActive: false,
    tPage: 1,
    wbQuery: '',
    wbTripId: '',
    wbPage: 1,
    pageSize: 15,
  }

  content.innerHTML = `
    <ul class="nav nav-tabs mb-3" id="ops-tabs">
      <li class="nav-item">
        <button class="nav-link active" data-tab="requests">
          <i class="bi bi-clipboard-check me-1"></i>Заявки и грузы
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="trips">
          <i class="bi bi-signpost-split me-1"></i>Рейсы
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="waybills">
          <i class="bi bi-file-earmark-text me-1"></i>Путевые листы
        </button>
      </li>
    </ul>
    <div id="ops-tab-body">${UI.loadingHtml('Загрузка справочников...')}</div>
  `

  content.querySelectorAll('#ops-tabs .nav-link').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.tab = btn.dataset.tab
      content.querySelectorAll('#ops-tabs .nav-link').forEach((b) =>
        b.classList.toggle('active', b === btn)
      )
      renderActiveTab()
    })
  })

  async function loadRefs() {
    const [clientsRes, vehiclesRes, driversRes, routesRes, tariffsRes] = await Promise.all([
      Api.request('/api/clients?page=1&page_size=100'),
      Api.request('/api/fleet/vehicles?page=1&page_size=100'),
      Api.request('/api/drivers?page=1&page_size=100'),
      Api.request('/api/routes?page=1&page_size=100'),
      Api.request('/api/tariffs?page=1&page_size=100'),
    ])
    state.refs.clients = clientsRes.items || []
    state.refs.vehicles = vehiclesRes.items || []
    state.refs.drivers = driversRes.items || []
    state.refs.routes = routesRes.items || []
    state.refs.tariffs = tariffsRes.items || []

    state.maps.vehiclesObj = new Map(state.refs.vehicles.map((v) => [v.id, v]))
    state.maps.vehicles = new Map(
      state.refs.vehicles.map((v) => [
        v.id,
        `${v.plate_number}${v.model ? ` (${v.model.model_name})` : ''}`,
      ])
    )
    state.maps.drivers = new Map(state.refs.drivers.map((d) => [d.id, d.full_name]))
    state.maps.routes = new Map(state.refs.routes.map((r) => [r.id, r.name]))
    state.maps.tariffs = new Map(state.refs.tariffs.map((t) => [t.id, t.name]))
  }

  function statusBadge(status) {
    const m = STATUS_META[status] || { label: status, badge: 'text-bg-light' }
    return `<span class="badge ${m.badge}">${UI.escape(m.label)}</span>`
  }

  function getModalHandles(sizeClass = 'modal-lg') {
    const modalEl = document.getElementById('app-modal')
    modalEl.querySelector('.modal-dialog').className = `modal-dialog modal-dialog-centered ${sizeClass}`
    return {
      modalEl,
      contentEl: modalEl.querySelector('.modal-content'),
      modal: bootstrap.Modal.getOrCreateInstance(modalEl),
    }
  }

  // =========================================================================
  // МАСТЕР 1: АВТОМАТИЧЕСКАЯ ОТПРАВКА ЗАЯВКИ В РЕЙС + ВЫПИСКА ПУТЕВОГО ЛИСТА
  // =========================================================================
  async function openDispatchWizard(requestId) {
    const { contentEl, modal } = getModalHandles('modal-lg')
    contentEl.innerHTML = `<div class="modal-body py-5">${UI.loadingHtml('Подбор свободного транспорта и водителей...')}</div>`
    modal.show()

    try {
      const opts = await Api.request(`/api/trips/dispatch-options/${requestId}`)
      const freeVehicles = opts.vehicles.filter((v) => v.available)
      const busyVehicles = opts.vehicles.filter((v) => !v.available)
      const freeDrivers = opts.drivers.filter((d) => d.available)
      const busyDrivers = opts.drivers.filter((d) => !d.available)

      const firstVeh = freeVehicles[0] || null
      const routesById = new Map(opts.routes.map((r) => [String(r.id), r]))
      const tariffsById = new Map(opts.tariffs.map((t) => [String(t.id), t]))
      const vehiclesById = new Map(opts.vehicles.map((v) => [String(v.id), v]))

      contentEl.innerHTML = `
        <form id="dispatch-wizard-form">
          <div class="modal-header">
            <div>
              <h5 class="modal-title fw-bold">Отправка заявки #${opts.request_id} в рейс</h5>
              <div class="small text-secondary">Автоматически создаст рейс, переведёт заявку в «В пути» и выпишет ${UI.escape(opts.next_waybill_number)}</div>
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <div class="alert alert-light border d-flex flex-wrap gap-3 py-2 px-3 small mb-3">
              <div>Клиент: <strong>${UI.escape(opts.client_name)}</strong></div>
              <div>Вес груза: <strong>${UI.formatNumber(opts.total_weight_kg)} кг</strong></div>
              <div>Требуется ВУ: <span class="badge text-bg-dark">${UI.escape(opts.required_category)}</span></div>
              <div>Свободных ТС: <strong>${freeVehicles.length}</strong> · Водителей: <strong>${freeDrivers.length}</strong></div>
            </div>

            <div id="dw-err" class="alert alert-danger py-2 small d-none"></div>

            <div class="row g-3">
              <div class="col-md-6">
                <label class="form-label small fw-semibold">Транспортное средство *</label>
                <select class="form-select" id="dw-vehicle" required>
                  ${
                    freeVehicles.length === 0
                      ? '<option value="">Нет свободных подходящих ТС</option>'
                      : `<optgroup label="Доступны и подходят по весу (${freeVehicles.length})">
                           ${freeVehicles
                             .map(
                               (v) =>
                                 `<option value="${v.id}">${UI.escape(v.plate_number)} · ${UI.escape(v.model_name)} (${UI.formatNumber(v.capacity_kg)} кг, ${UI.formatNumber(v.mileage)} км)${MAINT_TAG[v.maintenance_status] || ''}</option>`
                             )
                             .join('')}
                         </optgroup>`
                  }
                  ${
                    busyVehicles.length > 0
                      ? `<optgroup label="Недоступны (${busyVehicles.length})">
                           ${busyVehicles
                             .map(
                               (v) =>
                                 `<option value="${v.id}" disabled>${UI.escape(v.plate_number)} (${UI.escape(v.model_name)}) — ${UI.escape(v.unavailable_reason)}</option>`
                             )
                             .join('')}
                         </optgroup>`
                      : ''
                  }
                </select>
                <div id="dw-veh-hint" class="form-text"></div>
              </div>

              <div class="col-md-6">
                <label class="form-label small fw-semibold">Водитель *</label>
                <select class="form-select" id="dw-driver" required>
                  ${
                    freeDrivers.length === 0
                      ? '<option value="">Нет свободных водителей с нужной категорией</option>'
                      : `<optgroup label="Свободны с категорией ${UI.escape(opts.required_category)} (${freeDrivers.length})">
                           ${freeDrivers
                             .map(
                               (d) =>
                                 `<option value="${d.id}">${UI.escape(d.full_name)} (стаж ${d.experience_years} л., ${d.categories.join('/')})</option>`
                             )
                             .join('')}
                         </optgroup>`
                  }
                  ${
                    busyDrivers.length > 0
                      ? `<optgroup label="Недоступны (${busyDrivers.length})">
                           ${busyDrivers
                             .map(
                               (d) =>
                                 `<option value="${d.id}" disabled>${UI.escape(d.full_name)} — ${UI.escape(d.unavailable_reason)}</option>`
                             )
                             .join('')}
                         </optgroup>`
                      : ''
                  }
                </select>
              </div>

              <div class="col-md-6">
                <label class="form-label small fw-semibold">Маршрут *</label>
                <select class="form-select" id="dw-route" required>
                  ${opts.routes
                    .map(
                      (r) =>
                        `<option value="${r.id}">${UI.escape(r.name)} (${UI.formatNumber(r.total_distance_km)} км)</option>`
                    )
                    .join('')}
                </select>
              </div>

              <div class="col-md-6">
                <label class="form-label small fw-semibold">Тариф *</label>
                <select class="form-select" id="dw-tariff" required>
                  ${opts.tariffs
                    .map(
                      (t) =>
                        `<option value="${t.id}" ${t.id === opts.recommended_tariff_id ? 'selected' : ''}>${UI.escape(t.name)} (${UI.formatNumber(t.price_per_km)} ₽/км + ${UI.formatNumber(t.price_per_kg)} ₽/кг)</option>`
                    )
                    .join('')}
                </select>
              </div>

              <div class="col-md-6">
                <label class="form-label small fw-semibold">Время выезда</label>
                <input type="datetime-local" class="form-control" id="dw-dep" value="${UI.nowDateTimeInput()}" required />
              </div>

              <div class="col-md-6">
                <label class="form-label small fw-semibold">Топливо в баке при выезде (л)</label>
                <input type="number" step="0.01" min="0" class="form-control" id="dw-fuel" value="${firstVeh ? firstVeh.last_fuel_liters : 0}" required />
                <div class="form-text">Подтянуто автоматически из последнего закрытого ПЛ машины</div>
              </div>
            </div>

            <div class="mt-3 p-3 rounded bg-light border d-flex flex-wrap align-items-center justify-content-between gap-2">
              <div class="small text-secondary" id="dw-formula">—</div>
              <div class="fs-5 fw-bold text-primary" id="dw-cost">—</div>
            </div>
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Отмена</button>
            <button type="submit" id="dw-submit" class="btn btn-success" ${freeVehicles.length === 0 || freeDrivers.length === 0 ? 'disabled' : ''}>
              <i class="bi bi-send-check me-1"></i>Выпустить в рейс и оформить ПЛ
            </button>
          </div>
        </form>
      `

      const vehSel = document.getElementById('dw-vehicle')
      const routeSel = document.getElementById('dw-route')
      const tariffSel = document.getElementById('dw-tariff')
      const fuelInput = document.getElementById('dw-fuel')
      const vehHint = document.getElementById('dw-veh-hint')

      function updateVehicleInfo() {
        const v = vehiclesById.get(vehSel.value)
        if (!v) return
        fuelInput.value = v.last_fuel_liters
        const warn =
          v.maintenance_status === 'overdue'
            ? '<span class="text-danger fw-semibold">Внимание: у машины просрочено ТО!</span> '
            : v.maintenance_status === 'soon'
              ? '<span class="text-warning-emphasis">Скоро плановое ТО.</span> '
              : ''
        vehHint.innerHTML = `${warn}Одометр выезда в ПЛ: <strong>${UI.formatNumber(v.mileage)} км</strong>`
      }

      function updateCostPreview() {
        const r = routesById.get(routeSel.value)
        const t = tariffsById.get(tariffSel.value)
        if (!r || !t) return
        const dist = Number(r.total_distance_km)
        const w = Number(opts.total_weight_kg)
        const total = dist * Number(t.price_per_km) + w * Number(t.price_per_kg)
        document.getElementById('dw-formula').textContent =
          `${UI.formatNumber(dist)} км × ${UI.formatNumber(t.price_per_km)} ₽ + ${UI.formatNumber(w)} кг × ${UI.formatNumber(t.price_per_kg)} ₽`
        document.getElementById('dw-cost').textContent = UI.formatMoney(total)
      }

      vehSel.addEventListener('change', updateVehicleInfo)
      routeSel.addEventListener('change', updateCostPreview)
      tariffSel.addEventListener('change', updateCostPreview)
      updateVehicleInfo()
      updateCostPreview()

      document.getElementById('dispatch-wizard-form').addEventListener('submit', async (e) => {
        e.preventDefault()
        const errBox = document.getElementById('dw-err')
        const submitBtn = document.getElementById('dw-submit')
        errBox.classList.add('d-none')
        submitBtn.disabled = true
        try {
          const res = await Api.request('/api/trips/dispatch', {
            method: 'POST',
            body: JSON.stringify({
              request_id: opts.request_id,
              vehicle_id: Number(vehSel.value),
              driver_id: Number(document.getElementById('dw-driver').value),
              route_id: Number(routeSel.value),
              tariff_id: Number(tariffSel.value),
              departure_time: document.getElementById('dw-dep').value,
              fuel_start_liters: Number(fuelInput.value),
            }),
          })
          modal.hide()
          UI.toast(
            `Рейс #${res.trip.id} выпущен! Автоматически оформлен ${res.waybill.waybill_number}`,
            'success'
          )
          await loadRefs()
          loadRequestsTable()
        } catch (err) {
          errBox.textContent = err.message
          errBox.classList.remove('d-none')
          submitBtn.disabled = false
        }
      })
    } catch (err) {
      contentEl.innerHTML = `
        <div class="modal-header">
          <h5 class="modal-title">Ошибка</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">${UI.errorHtml(err.message)}</div>
      `
    }
  }

  // =========================================================================
  // МАСТЕР 2: ЗАВЕРШЕНИЕ РЕЙСА В 1 КЛИК (ПЛ + ПРОБЕГ ТС + СТАТУС ЗАЯВКИ)
  // =========================================================================
  async function openCompleteTripWizard(tripId) {
    const { contentEl, modal } = getModalHandles('modal-lg')
    contentEl.innerHTML = `<div class="modal-body py-5">${UI.loadingHtml('Расчёт пробега и топливного баланса...')}</div>`
    modal.show()

    try {
      const p = await Api.request(`/api/trips/${tripId}/close-preview`)

      contentEl.innerHTML = `
        <form id="complete-trip-form">
          <div class="modal-header">
            <div>
              <h5 class="modal-title fw-bold">Завершение рейса #${p.trip_id} (${UI.escape(p.plate_number)})</h5>
              <div class="small text-secondary">Закроет ${UI.escape(p.waybill_number || 'путевой лист')}, обновит пробег ТС и переведёт заявку #${p.request_id} в «Завершена»</div>
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <div class="alert alert-light border d-flex flex-wrap gap-3 py-2 px-3 small mb-3">
              <div>Маршрут: <strong>${UI.escape(p.route_name)}</strong> (${UI.formatNumber(p.route_distance_km)} км)</div>
              <div>Одометр выезда: <strong>${UI.formatNumber(p.odometer_start)} км</strong></div>
              <div>Топливо выезд: <strong>${UI.formatNumber(p.fuel_start_liters)} л</strong></div>
              <div>Заправлено в рейсе: <strong class="text-primary">+${UI.formatNumber(p.refueled_liters)} л</strong></div>
            </div>

            <div id="ct-err" class="alert alert-danger py-2 small d-none"></div>

            <div class="row g-3">
              <div class="col-md-4">
                <label class="form-label small fw-semibold">Время прибытия *</label>
                <input type="datetime-local" class="form-control" id="ct-arr" value="${UI.nowDateTimeInput()}" required />
              </div>
              <div class="col-md-4">
                <label class="form-label small fw-semibold">Одометр при возврате (км) *</label>
                <input type="number" class="form-control" id="ct-odo" min="${p.odometer_start}" value="${p.suggested_odometer_end}" required />
                <div class="form-text">Рекомендовано: ${UI.formatNumber(p.suggested_odometer_end)} км</div>
              </div>
              <div class="col-md-4">
                <label class="form-label small fw-semibold">Остаток топлива в баке (л) *</label>
                <input type="number" step="0.01" min="0" class="form-control" id="ct-fuel" value="${p.suggested_fuel_end_liters}" required />
                <div class="form-text">По норме (${UI.formatNumber(p.base_fuel_consumption)} л/100): ~${UI.formatNumber(p.suggested_fuel_end_liters)} л</div>
              </div>
            </div>

            <div class="mt-3 p-3 rounded bg-light border d-flex flex-wrap align-items-center justify-content-between gap-2 small">
              <div id="ct-calc-dist">Пробег за рейс: —</div>
              <div id="ct-calc-fuel">Фактический расход: —</div>
            </div>
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Отмена</button>
            <button type="submit" id="ct-submit" class="btn btn-success">
              <i class="bi bi-check2-circle me-1"></i>Закрыть рейс и путевой лист
            </button>
          </div>
        </form>
      `

      const odoInput = document.getElementById('ct-odo')
      const fuelInput = document.getElementById('ct-fuel')

      function recalc() {
        const dist = Number(odoInput.value) - Number(p.odometer_start)
        const burned = Number(p.fuel_start_liters) + Number(p.refueled_liters) - Number(fuelInput.value)
        const rate = dist > 0 && burned >= 0 ? (burned / dist) * 100 : null
        document.getElementById('ct-calc-dist').innerHTML = `Пробег за рейс: <strong>${UI.formatNumber(Math.max(0, dist))} км</strong>`
        document.getElementById('ct-calc-fuel').innerHTML =
          `Израсходовано: <strong>${UI.formatNumber(burned)} л</strong>${
            rate !== null ? ` (<strong>${UI.formatNumber(rate)} л/100 км</strong> при норме ${UI.formatNumber(p.base_fuel_consumption)})` : ''
          }`
      }

      odoInput.addEventListener('input', recalc)
      fuelInput.addEventListener('input', recalc)
      recalc()

      document.getElementById('complete-trip-form').addEventListener('submit', async (e) => {
        e.preventDefault()
        const errBox = document.getElementById('ct-err')
        const submitBtn = document.getElementById('ct-submit')
        errBox.classList.add('d-none')
        submitBtn.disabled = true
        try {
          const res = await Api.request(`/api/trips/${tripId}/complete`, {
            method: 'POST',
            body: JSON.stringify({
              odometer_end: Number(odoInput.value),
              fuel_end_liters: Number(fuelInput.value),
              arrival_time: document.getElementById('ct-arr').value,
            }),
          })
          modal.hide()
          UI.toast(
            `Рейс #${tripId} завершён! Пробег ТС обновлён до ${UI.formatNumber(res.vehicle_mileage)} км`,
            'success'
          )
          await loadRefs()
          loadTripsTable()
        } catch (err) {
          errBox.textContent = err.message
          errBox.classList.remove('d-none')
          submitBtn.disabled = false
        }
      })
    } catch (err) {
      contentEl.innerHTML = `
        <div class="modal-header">
          <h5 class="modal-title">Ошибка</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">${UI.errorHtml(err.message)}</div>
      `
    }
  }

  // =========================================================================
  // БЫСТРАЯ ЗАПРАВКА ПРЯМО ИЗ АКТИВНОГО РЕЙСА (без поиска ID машины/рейса)
  // =========================================================================
  function openQuickFuelModal(trip) {
    const veh = state.maps.vehiclesObj.get(trip.vehicle_id)
    const vehLabel = state.maps.vehicles.get(trip.vehicle_id) || `ТС #${trip.vehicle_id}`
    const routeLabel = state.maps.routes.get(trip.route_id) || `Маршрут #${trip.route_id}`
    const { contentEl, modal } = getModalHandles('')

    contentEl.innerHTML = `
      <form id="qf-form">
        <div class="modal-header">
          <div>
            <h5 class="modal-title fw-bold">Заправка в рейсе #${trip.id}</h5>
            <div class="small text-secondary">${UI.escape(vehLabel)} · ${UI.escape(routeLabel)}</div>
          </div>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <div id="qf-err" class="alert alert-danger py-2 small d-none"></div>
          <div class="row g-3">
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Дата и время *</label>
              <input type="datetime-local" class="form-control" id="qf-date" value="${UI.nowDateTimeInput()}" required />
            </div>
            <div class="col-md-6">
              <label class="form-label small fw-semibold">Одометр на АЗС (км) *</label>
              <input type="number" class="form-control" id="qf-odo" min="${veh ? veh.mileage : 0}" value="${veh ? veh.mileage : 0}" required />
            </div>
            <div class="col-md-4">
              <label class="form-label small fw-semibold">Объём (л) *</label>
              <input type="number" step="0.01" min="0.01" class="form-control" id="qf-liters" placeholder="350" required />
            </div>
            <div class="col-md-4">
              <label class="form-label small fw-semibold">Цена за литр (₽)</label>
              <input type="number" step="0.01" min="1" class="form-control" id="qf-price" value="66.50" />
            </div>
            <div class="col-md-4">
              <label class="form-label small fw-semibold">Итого сумма (₽) *</label>
              <input type="number" step="0.01" min="0" class="form-control" id="qf-sum" required />
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Отмена</button>
          <button type="submit" id="qf-submit" class="btn btn-primary">
            <i class="bi bi-fuel-pump me-1"></i>Сохранить заправку
          </button>
        </div>
      </form>
    `
    modal.show()

    const litersEl = document.getElementById('qf-liters')
    const priceEl = document.getElementById('qf-price')
    const sumEl = document.getElementById('qf-sum')

    function syncSum() {
      const l = Number(litersEl.value)
      const p = Number(priceEl.value)
      if (l > 0 && p > 0) sumEl.value = (l * p).toFixed(2)
    }
    litersEl.addEventListener('input', syncSum)
    priceEl.addEventListener('input', syncSum)

    document.getElementById('qf-form').addEventListener('submit', async (e) => {
      e.preventDefault()
      const errBox = document.getElementById('qf-err')
      const submitBtn = document.getElementById('qf-submit')
      errBox.classList.add('d-none')
      submitBtn.disabled = true
      try {
        await Api.request('/api/fleet/fuelings', {
          method: 'POST',
          body: JSON.stringify({
            vehicle_id: trip.vehicle_id,
            trip_id: trip.id,
            fueling_date: document.getElementById('qf-date').value,
            odometer_km: Number(document.getElementById('qf-odo').value),
            volume_liters: Number(litersEl.value),
            total_sum: Number(sumEl.value),
          }),
        })
        modal.hide()
        UI.toast(`Заправка для рейса #${trip.id} (${vehLabel}) сохранена`)
      } catch (err) {
        errBox.textContent = err.message
        errBox.classList.remove('d-none')
        submitBtn.disabled = false
      }
    })
  }

  // --- Вкладка 1: Заявки и грузы ---
  function renderRequestsTab() {
    const body = document.getElementById('ops-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="req-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <select class="form-select form-select-sm" style="width: 240px" id="req-filter-client">
              <option value="">Все клиенты</option>
              ${state.refs.clients
                .map(
                  (c) =>
                    `<option value="${c.id}" ${String(c.id) === String(state.reqClientId) ? 'selected' : ''}>${UI.escape(c.name)}</option>`
                )
                .join('')}
            </select>
            <select class="form-select form-select-sm" style="width: 170px" id="req-filter-status">
              <option value="">Все статусы</option>
              ${STATUS_OPTIONS.map(
                (s) =>
                  `<option value="${s.value}" ${s.value === state.reqStatus ? 'selected' : ''}>${UI.escape(s.label)}</option>`
              ).join('')}
            </select>
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Применить
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-request" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Новая заявка
                 </button>`
              : ''
          }
        </div>
        <div id="req-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('req-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.reqClientId = document.getElementById('req-filter-client').value
      state.reqStatus = document.getElementById('req-filter-status').value
      state.reqPage = 1
      loadRequestsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-request').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Создать заявку на перевозку',
          size: 'modal-lg',
          submitLabel: 'Создать',
          fields: [
            {
              name: 'client_id',
              label: 'Клиент',
              type: 'select',
              valueType: 'number',
              required: true,
              options: state.refs.clients.map((c) => ({ value: c.id, label: c.name })),
            },
            {
              name: 'request_date',
              label: 'Дата заявки',
              type: 'date',
              col: 'col-md-6',
              defaultValue: UI.todayInput(),
            },
            {
              name: 'status',
              label: 'Статус',
              type: 'select',
              required: true,
              col: 'col-md-6',
              defaultValue: 'new',
              options: STATUS_OPTIONS,
            },
            {
              name: 'cargo_desc',
              label: 'Груз: описание',
              type: 'text',
              required: true,
              placeholder: 'Стройматериалы на поддонах',
            },
            {
              name: 'cargo_weight',
              label: 'Вес груза (кг)',
              type: 'number',
              required: true,
              min: 0.01,
              step: '0.01',
              col: 'col-md-6',
            },
            {
              name: 'cargo_volume',
              label: 'Объём груза (м³)',
              type: 'number',
              required: true,
              min: 0.01,
              step: '0.01',
              col: 'col-md-6',
            },
          ],
          onSubmit: async (raw) => {
            const cargos = raw.cargo_desc
              ? [{ description: raw.cargo_desc, weight_kg: raw.cargo_weight, volume_m3: raw.cargo_volume }]
              : []
            await Api.request('/api/requests', {
              method: 'POST',
              body: JSON.stringify({
                client_id: raw.client_id,
                request_date: raw.request_date,
                status: raw.status,
                cargos,
              }),
            })
            UI.toast('Заявка создана — теперь можно отправить её в рейс одной кнопкой')
            loadRequestsTable()
          },
        })
      })
    }

    loadRequestsTable()
  }

  async function loadRequestsTable() {
    const wrap = document.getElementById('req-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        client_id: state.reqClientId,
        status: state.reqStatus,
        page: state.reqPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/requests${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Заявки не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Дата</th>
                <th>Клиент</th>
                <th>Статус</th>
                <th>Грузы</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map((r) => {
                  const canDispatch = canEdit && ['new', 'confirmed'].includes(r.status)
                  const cargoHtml = (r.cargos || [])
                    .map(
                      (g) => `
                        <div class="small d-flex align-items-center gap-1">
                          <span>${UI.escape(g.description)} — <strong>${UI.formatNumber(g.weight_kg)} кг</strong> / ${UI.formatNumber(g.volume_m3)} м³</span>
                          ${
                            canEdit
                              ? `<button class="btn btn-link btn-sm text-danger p-0 ms-1" data-del-cargo="${g.id}" title="Удалить груз">
                                   <i class="bi bi-x-circle"></i>
                                 </button>`
                              : ''
                          }
                        </div>
                      `
                    )
                    .join('')
                  return `
                    <tr>
                      <td class="text-secondary">#${r.id}</td>
                      <td class="text-nowrap">${UI.formatDate(r.request_date)}</td>
                      <td class="fw-medium">${UI.escape(r.client?.name || `Клиент #${r.client_id}`)}</td>
                      <td class="text-nowrap">${statusBadge(r.status)}</td>
                      <td>
                        ${cargoHtml || '<span class="text-secondary small">Грузы не указаны</span>'}
                      </td>
                      ${
                        canEdit
                          ? `<td class="text-end text-nowrap">
                               ${
                                 canDispatch
                                   ? `<button class="btn btn-success btn-sm me-1" data-dispatch="${r.id}" title="Подобрать ТС, водителя и выписать ПЛ автоматически">
                                        <i class="bi bi-send-check me-1"></i>В рейс
                                      </button>`
                                   : ''
                               }
                               <button class="btn btn-outline-primary btn-sm me-1" data-add-cargo="${r.id}" title="Добавить груз">
                                 <i class="bi bi-box-seam"></i>
                               </button>
                               <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${r.id}" title="Изменить статус/дату">
                                 <i class="bi bi-pencil"></i>
                               </button>
                               <button class="btn btn-outline-danger btn-sm" data-del="${r.id}" title="Удалить заявку">
                                 <i class="bi bi-trash"></i>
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
      `

      wrap.appendChild(
        UI.renderPagination({
          total: data.total,
          page: data.page,
          pageSize: data.page_size,
          onChange: (nextPage) => {
            state.reqPage = nextPage
            loadRequestsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-dispatch]').forEach((btn) => {
          btn.addEventListener('click', () => openDispatchWizard(Number(btn.dataset.dispatch)))
        })

        wrap.querySelectorAll('[data-add-cargo]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const reqId = Number(btn.dataset.addCargo)
            UI.openFormModal({
              title: `Добавить груз в заявку #${reqId}`,
              submitLabel: 'Добавить',
              fields: [
                { name: 'description', label: 'Описание груза', type: 'text', required: true },
                { name: 'weight_kg', label: 'Вес (кг)', type: 'number', required: true, min: 0.01, step: '0.01', col: 'col-md-6' },
                { name: 'volume_m3', label: 'Объём (м³)', type: 'number', required: true, min: 0.01, step: '0.01', col: 'col-md-6' },
              ],
              onSubmit: async (payload) => {
                await Api.request('/api/cargos', {
                  method: 'POST',
                  body: JSON.stringify({ ...payload, request_id: reqId }),
                })
                UI.toast('Груз добавлен')
                loadRequestsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del-cargo]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const cargoId = Number(btn.dataset.delCargo)
            if (!confirm(`Удалить позицию груза #${cargoId}?`)) return
            try {
              await Api.request(`/api/cargos/${cargoId}`, { method: 'DELETE' })
              UI.toast('Груз удалён', 'warning')
              loadRequestsTable()
            } catch (err) {
              UI.toast(err.message, 'danger')
            }
          })
        })

        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать заявку #${item.id}`,
              values: item,
              fields: [
                { name: 'request_date', label: 'Дата заявки', type: 'date', required: true, col: 'col-md-6' },
                { name: 'status', label: 'Статус', type: 'select', required: true, col: 'col-md-6', options: STATUS_OPTIONS },
              ],
              onSubmit: async (payload) => {
                await Api.request(`/api/requests/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Заявка обновлена')
                loadRequestsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить заявку #${item.id}?`)) return
            try {
              await Api.request(`/api/requests/${item.id}`, { method: 'DELETE' })
              UI.toast('Заявка удалена', 'warning')
              loadRequestsTable()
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

  // --- Вкладка 2: Рейсы ---
  function tripFields(isEdit = false) {
    const fields = []
    if (!isEdit) {
      fields.push({
        name: 'request_id',
        label: 'ID заявки',
        type: 'number',
        required: true,
        min: 1,
        col: 'col-md-4',
      })
    }
    fields.push(
      {
        name: 'vehicle_id',
        label: 'Транспортное средство',
        type: 'select',
        valueType: 'number',
        required: true,
        col: isEdit ? 'col-md-6' : 'col-md-8',
        options: state.refs.vehicles.map((v) => ({
          value: v.id,
          label: state.maps.vehicles.get(v.id) || `ТС #${v.id}`,
        })),
      },
      {
        name: 'driver_id',
        label: 'Водитель',
        type: 'select',
        valueType: 'number',
        required: true,
        col: 'col-md-6',
        options: state.refs.drivers.map((d) => ({ value: d.id, label: d.full_name })),
      },
      {
        name: 'route_id',
        label: 'Маршрут',
        type: 'select',
        valueType: 'number',
        required: true,
        col: 'col-md-6',
        options: state.refs.routes.map((r) => ({
          value: r.id,
          label: `${r.name} (${UI.formatNumber(r.total_distance_km)} км)`,
        })),
      },
      {
        name: 'tariff_id',
        label: 'Тариф',
        type: 'select',
        valueType: 'number',
        required: true,
        col: 'col-md-6',
        options: state.refs.tariffs.map((t) => ({
          value: t.id,
          label: `${t.name} (${UI.formatNumber(t.price_per_km)} ₽/км)`,
        })),
      },
      {
        name: 'total_cost',
        label: 'Стоимость (пусто = авторасчёт)',
        type: 'number',
        min: 0,
        step: '0.01',
        col: 'col-md-6',
        placeholder: 'Рассчитается автоматически',
      },
      {
        name: 'departure_time',
        label: 'Время отправления',
        type: 'datetime-local',
        required: true,
        col: 'col-md-6',
        defaultValue: UI.nowDateTimeInput(),
      },
      {
        name: 'arrival_time',
        label: 'Время прибытия (необязательно)',
        type: 'datetime-local',
        col: 'col-md-6',
      }
    )
    return fields
  }

  function renderTripsTab() {
    const body = document.getElementById('ops-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="t-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <select class="form-select form-select-sm" style="width: 210px" id="t-filter-vehicle">
              <option value="">Все ТС</option>
              ${state.refs.vehicles
                .map(
                  (v) =>
                    `<option value="${v.id}" ${String(v.id) === String(state.tVehicleId) ? 'selected' : ''}>${UI.escape(state.maps.vehicles.get(v.id))}</option>`
                )
                .join('')}
            </select>
            <select class="form-select form-select-sm" style="width: 200px" id="t-filter-driver">
              <option value="">Все водители</option>
              ${state.refs.drivers
                .map(
                  (d) =>
                    `<option value="${d.id}" ${String(d.id) === String(state.tDriverId) ? 'selected' : ''}>${UI.escape(d.full_name)}</option>`
                )
                .join('')}
            </select>
            <div class="form-check form-check-inline mb-0 ms-1">
              <input class="form-check-input" type="checkbox" id="t-only-active" ${state.tOnlyActive ? 'checked' : ''} />
              <label class="form-check-label small" for="t-only-active">Только в пути</label>
            </div>
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
        </div>
        <div id="t-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('t-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.tVehicleId = document.getElementById('t-filter-vehicle').value
      state.tDriverId = document.getElementById('t-filter-driver').value
      state.tOnlyActive = document.getElementById('t-only-active').checked
      state.tPage = 1
      loadTripsTable()
    })

    document.getElementById('t-only-active').addEventListener('change', () => {
      state.tOnlyActive = document.getElementById('t-only-active').checked
      state.tPage = 1
      loadTripsTable()
    })

    loadTripsTable()
  }

  async function loadTripsTable() {
    const wrap = document.getElementById('t-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        vehicle_id: state.tVehicleId,
        driver_id: state.tDriverId,
        only_active: state.tOnlyActive ? 'true' : '',
        page: state.tPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/trips${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Рейсы не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Заявка</th>
                <th>ТС</th>
                <th>Водитель</th>
                <th>Маршрут / Тариф</th>
                <th>Отправление → Прибытие</th>
                <th class="text-end">Стоимость</th>
                ${canEdit || canFuel ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map((t) => {
                  const isInProgress = !t.arrival_time
                  const costHtml = isInProgress
                    ? `<div class="text-secondary">${UI.formatMoney(t.total_cost)}</div>
                       <div class="text-warning-emphasis" style="font-size: 11px">план (в пути)</div>`
                    : `<span class="fw-semibold">${UI.formatMoney(t.total_cost)}</span>`
                  return `
                    <tr>
                      <td class="text-secondary">#${t.id}</td>
                      <td><span class="badge text-bg-light border text-dark">#${t.request_id}</span></td>
                      <td class="fw-medium text-nowrap">${UI.escape(state.maps.vehicles.get(t.vehicle_id) || `ТС #${t.vehicle_id}`)}</td>
                      <td class="small">${UI.escape(state.maps.drivers.get(t.driver_id) || `Водитель #${t.driver_id}`)}</td>
                      <td>
                        <div class="small fw-medium">${UI.escape(state.maps.routes.get(t.route_id) || `Маршрут #${t.route_id}`)}</div>
                        <div class="text-secondary" style="font-size: 12px">${UI.escape(state.maps.tariffs.get(t.tariff_id) || `Тариф #${t.tariff_id}`)}</div>
                      </td>
                      <td class="small text-nowrap">
                        <div>${UI.formatDateTime(t.departure_time)}</div>
                        <div class="text-secondary">${t.arrival_time ? UI.formatDateTime(t.arrival_time) : '<span class="badge text-bg-warning">В пути</span>'}</div>
                      </td>
                      <td class="text-end text-nowrap">${costHtml}</td>
                      ${
                        canEdit || canFuel
                          ? `<td class="text-end text-nowrap">
                               ${
                                 isInProgress && canFuel
                                   ? `<button class="btn btn-outline-info btn-sm me-1" data-quick-fuel="${t.id}" title="Заправить машину в этом рейсе">
                                        <i class="bi bi-fuel-pump me-1"></i>Заправка
                                      </button>`
                                   : ''
                               }
                               ${
                                 isInProgress && canEdit
                                   ? `<button class="btn btn-success btn-sm me-1" data-complete-trip="${t.id}" title="Закрыть рейс, ПЛ, пробег и заявку в 1 клик">
                                        <i class="bi bi-check2-circle me-1"></i>Завершить
                                      </button>`
                                   : ''
                               }
                               ${
                                 canEdit
                                   ? `<button class="btn btn-outline-secondary btn-sm me-1" data-edit="${t.id}" title="Редактировать">
                                        <i class="bi bi-pencil"></i>
                                      </button>
                                      <button class="btn btn-outline-danger btn-sm" data-del="${t.id}" title="Удалить">
                                        <i class="bi bi-trash"></i>
                                      </button>`
                                   : ''
                               }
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
      `

      wrap.appendChild(
        UI.renderPagination({
          total: data.total,
          page: data.page,
          pageSize: data.page_size,
          onChange: (nextPage) => {
            state.tPage = nextPage
            loadTripsTable()
          },
        })
      )

      wrap.querySelectorAll('[data-complete-trip]').forEach((btn) => {
        btn.addEventListener('click', () => openCompleteTripWizard(Number(btn.dataset.completeTrip)))
      })

      wrap.querySelectorAll('[data-quick-fuel]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const item = items.find((x) => x.id === Number(btn.dataset.quickFuel))
          if (item) openQuickFuelModal(item)
        })
      })

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать рейс #${item.id}`,
              size: 'modal-lg',
              fields: tripFields(true),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/trips/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Рейс обновлён')
                loadTripsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить рейс #${item.id}?`)) return
            try {
              await Api.request(`/api/trips/${item.id}`, { method: 'DELETE' })
              UI.toast('Рейс удалён', 'warning')
              loadTripsTable()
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

  // --- Вкладка 3: Путевые листы ---
  function waybillFields(isEdit = false) {
    const fields = []
    if (!isEdit) {
      fields.push({
        name: 'trip_id',
        label: 'ID рейса',
        type: 'number',
        required: true,
        min: 1,
        col: 'col-md-4',
      })
    }
    fields.push(
      {
        name: 'waybill_number',
        label: 'Номер путевого листа',
        type: 'text',
        required: true,
        col: isEdit ? 'col-md-6' : 'col-md-4',
        placeholder: 'ПЛ-2026-01201',
      },
      {
        name: 'issue_date',
        label: 'Дата выдачи',
        type: 'date',
        col: isEdit ? 'col-md-6' : 'col-md-4',
        defaultValue: UI.todayInput(),
      },
      {
        name: 'odometer_start',
        label: 'Одометр выезд (км)',
        type: 'number',
        required: true,
        min: 0,
        col: 'col-md-6',
      },
      {
        name: 'odometer_end',
        label: 'Одометр возврат (км)',
        type: 'number',
        min: 0,
        col: 'col-md-6',
      },
      {
        name: 'fuel_start_liters',
        label: 'Топливо при выезде (л)',
        type: 'number',
        required: true,
        min: 0,
        step: '0.01',
        col: 'col-md-6',
      },
      {
        name: 'fuel_end_liters',
        label: 'Топливо при возврате (л)',
        type: 'number',
        min: 0,
        step: '0.01',
        col: 'col-md-6',
      }
    )
    return fields
  }

  function renderWaybillsTab() {
    const body = document.getElementById('ops-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="wb-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 220px"
              id="wb-search-q"
              placeholder="Номер путевого листа..."
              value="${UI.escape(state.wbQuery)}"
            />
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 130px"
              id="wb-filter-trip"
              min="1"
              placeholder="ID рейса"
              value="${UI.escape(state.wbTripId)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
        </div>
        <div id="wb-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('wb-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.wbQuery = document.getElementById('wb-search-q').value.trim()
      state.wbTripId = document.getElementById('wb-filter-trip').value.trim()
      state.wbPage = 1
      loadWaybillsTable()
    })

    loadWaybillsTable()
  }

  async function loadWaybillsTable() {
    const wrap = document.getElementById('wb-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.wbQuery,
        trip_id: state.wbTripId,
        page: state.wbPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/waybills${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Путевые листы не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>Номер</th>
                <th>Рейс</th>
                <th>Дата выдачи</th>
                <th class="text-end">Одометр (выезд → возврат)</th>
                <th class="text-end">Пробег</th>
                <th class="text-end">Топливо (выезд → возврат)</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map((w) => {
                  const isOpen = w.odometer_end === null || w.odometer_end === undefined
                  const dist = !isOpen
                    ? `${UI.formatNumber(w.odometer_end - w.odometer_start)} км`
                    : '<span class="badge text-bg-warning">Открыт</span>'
                  return `
                    <tr>
                      <td class="font-monospace fw-semibold text-nowrap">${UI.escape(w.waybill_number)}</td>
                      <td><span class="badge text-bg-light border text-dark">Рейс #${w.trip_id}</span></td>
                      <td class="text-nowrap">${UI.formatDate(w.issue_date)}</td>
                      <td class="text-end text-nowrap">
                        ${UI.formatNumber(w.odometer_start)} → ${w.odometer_end !== null ? UI.formatNumber(w.odometer_end) : '—'} км
                      </td>
                      <td class="text-end fw-semibold text-nowrap">${dist}</td>
                      <td class="text-end text-nowrap">
                        ${UI.formatNumber(w.fuel_start_liters)} → ${w.fuel_end_liters !== null ? UI.formatNumber(w.fuel_end_liters) : '—'} л
                      </td>
                      ${
                        canEdit
                          ? `<td class="text-end text-nowrap">
                               ${
                                 isOpen
                                   ? `<button class="btn btn-success btn-sm me-1" data-complete-wb-trip="${w.trip_id}" title="Закрыть рейс и ПЛ">
                                        <i class="bi bi-check2-circle me-1"></i>Закрыть
                                      </button>`
                                   : ''
                               }
                               <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${w.id}" title="Редактировать">
                                 <i class="bi bi-pencil"></i>
                               </button>
                               <button class="btn btn-outline-danger btn-sm" data-del="${w.id}" title="Удалить">
                                 <i class="bi bi-trash"></i>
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
      `

      wrap.appendChild(
        UI.renderPagination({
          total: data.total,
          page: data.page,
          pageSize: data.page_size,
          onChange: (nextPage) => {
            state.wbPage = nextPage
            loadWaybillsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-complete-wb-trip]').forEach((btn) => {
          btn.addEventListener('click', () => openCompleteTripWizard(Number(btn.dataset.completeWbTrip)))
        })

        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Путевой лист ${item.waybill_number}`,
              size: 'modal-lg',
              fields: waybillFields(true),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/waybills/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Путевой лист обновлён')
                loadWaybillsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить путевой лист ${item.waybill_number}?`)) return
            try {
              await Api.request(`/api/waybills/${item.id}`, { method: 'DELETE' })
              UI.toast('Путевой лист удалён', 'warning')
              loadWaybillsTable()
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
    if (state.tab === 'requests') renderRequestsTab()
    else if (state.tab === 'trips') renderTripsTab()
    else renderWaybillsTab()
  }

  try {
    await loadRefs()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

window.Pages = window.Pages || {}

window.Pages.vehicles = async function renderVehiclesPage() {
  const content = document.getElementById('page-content')
  const canEdit = ['admin', 'mechanic'].includes(Api.getUser()?.role)

  const state = {
    tab: 'vehicles',
    modelsCache: [],
    vQuery: '',
    vModelId: '',
    vPage: 1,
    mQuery: '',
    mPage: 1,
    pageSize: 15,
  }

  function renderMainShell() {
    document.getElementById('page-title').textContent = 'Автопарк'
    content.innerHTML = `
      <ul class="nav nav-tabs mb-3" id="fleet-tabs">
        <li class="nav-item">
          <button class="nav-link ${state.tab === 'vehicles' ? 'active' : ''}" data-tab="vehicles">
            <i class="bi bi-truck me-1"></i>Транспортные средства
          </button>
        </li>
        <li class="nav-item">
          <button class="nav-link ${state.tab === 'models' ? 'active' : ''}" data-tab="models">
            <i class="bi bi-layers me-1"></i>Модели ТС
          </button>
        </li>
      </ul>
      <div id="fleet-tab-body"></div>
    `

    content.querySelectorAll('#fleet-tabs .nav-link').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.tab = btn.dataset.tab
        content.querySelectorAll('#fleet-tabs .nav-link').forEach((b) =>
          b.classList.toggle('active', b === btn)
        )
        renderActiveTab()
      })
    })
  }

  async function refreshModelsCache() {
    const res = await Api.request('/api/fleet/vehicle-models?page=1&page_size=100')
    state.modelsCache = res.items || []
  }

  function vehicleFields() {
    return [
      {
        name: 'model_id',
        label: 'Модель ТС',
        type: 'select',
        valueType: 'number',
        required: true,
        options: state.modelsCache.map((m) => ({
          value: m.id,
          label: `${m.model_name} (${UI.formatNumber(m.capacity_kg)} кг)`,
        })),
      },
      {
        name: 'plate_number',
        label: 'Госномер',
        type: 'text',
        required: true,
        col: 'col-md-6',
        placeholder: 'А123ВС31',
      },
      {
        name: 'mileage',
        label: 'Пробег (км)',
        type: 'number',
        required: true,
        min: 0,
        col: 'col-md-6',
        defaultValue: 0,
      },
    ]
  }

  function modelFields() {
    return [
      {
        name: 'model_name',
        label: 'Название модели',
        type: 'text',
        required: true,
        placeholder: 'КАМАЗ-54901',
      },
      {
        name: 'capacity_kg',
        label: 'Грузоподъёмность (кг)',
        type: 'number',
        required: true,
        min: 1,
        col: 'col-md-6',
      },
      {
        name: 'base_fuel_consumption',
        label: 'Базовый расход (л/100 км)',
        type: 'number',
        required: true,
        min: 0.1,
        step: '0.01',
        col: 'col-md-6',
      },
      {
        name: 'service_interval_km',
        label: 'Интервал ТО (км)',
        type: 'number',
        required: true,
        min: 1,
        col: 'col-md-6',
        defaultValue: 15000,
      },
      {
        name: 'service_interval_days',
        label: 'Интервал ТО (дней)',
        type: 'number',
        required: true,
        min: 1,
        col: 'col-md-6',
        defaultValue: 180,
      },
    ]
  }

  // =========================================================================
  // КАРТОЧКА АВТОМОБИЛЯ (вся сводка по одной машине на одном экране)
  // =========================================================================
  async function openVehicleCard(vehicleId, initialTab = 'timeline') {
    content.innerHTML = UI.loadingHtml('Загрузка полной карточки автомобиля...')

    try {
      const [
        vehicleRes,
        tripsRes,
        maintRes,
        fuelRes,
        driversRes,
        routesRes,
        tariffsRes,
      ] = await Promise.allSettled([
        Api.request(`/api/fleet/vehicles/${vehicleId}`),
        Api.request(`/api/trips?vehicle_id=${vehicleId}&page=1&page_size=100`),
        Api.request(`/api/fleet/maintenance?vehicle_id=${vehicleId}&page=1&page_size=100`),
        Api.request(`/api/fleet/fuelings?vehicle_id=${vehicleId}&page=1&page_size=100`),
        Api.request('/api/drivers?page=1&page_size=100'),
        Api.request('/api/routes?page=1&page_size=100'),
        ['admin', 'dispatcher'].includes(Api.getUser()?.role) ? Api.request('/api/tariffs?page=1&page_size=100') : Promise.resolve({ items: [] }),
      ])

      if (vehicleRes.status !== 'fulfilled') {
        throw new Error(vehicleRes.reason?.message || 'Не удалось загрузить данные ТС')
      }

      const vehicle = vehicleRes.value
      const model = vehicle.model || state.modelsCache.find((m) => m.id === vehicle.model_id) || null
      const trips = tripsRes.status === 'fulfilled' ? tripsRes.value.items || [] : []
      const maintenance = maintRes.status === 'fulfilled' ? maintRes.value.items || [] : []
      const fuelings = fuelRes.status === 'fulfilled' ? fuelRes.value.items || [] : []
      const driversMap = new Map(
        (driversRes.status === 'fulfilled' ? driversRes.value.items || [] : []).map((d) => [d.id, d.full_name])
      )
      const routesMap = new Map(
        (routesRes.status === 'fulfilled' ? routesRes.value.items || [] : []).map((r) => [r.id, r])
      )
      const tariffsMap = new Map(
        (tariffsRes.status === 'fulfilled' ? tariffsRes.value.items || [] : []).map((t) => [t.id, t.name])
      )

      // Подгружаем путевые листы для рейсов этой машины
      const waybillMap = new Map()
      const tripsForWaybills = trips.slice(0, 100)
      const wbResults = await Promise.allSettled(
        tripsForWaybills.map((t) => Api.request(`/api/waybills?trip_id=${t.id}&page=1&page_size=1`))
      )
      wbResults.forEach((res, idx) => {
        if (res.status === 'fulfilled' && res.value.items && res.value.items.length > 0) {
          waybillMap.set(tripsForWaybills[idx].id, res.value.items[0])
        }
      })

      // Группировка заправок по trip_id для проверки баланса в каждом рейсе
      const fuelingsByTrip = new Map()
      fuelings.forEach((f) => {
        if (f.trip_id) {
          if (!fuelingsByTrip.has(f.trip_id)) fuelingsByTrip.set(f.trip_id, [])
          fuelingsByTrip.get(f.trip_id).push(f)
        }
      })

      // Сводные KPI: разделяем фактическую выручку (завершённые рейсы) и план (рейсы в пути)
      const completedTrips = trips.filter((t) => t.arrival_time !== null && t.arrival_time !== undefined)
      const activeTrips = trips.filter((t) => t.arrival_time === null || t.arrival_time === undefined)
      const totalRevenue = completedTrips.reduce((s, t) => s + Number(t.total_cost || 0), 0)
      const pendingRevenue = activeTrips.reduce((s, t) => s + Number(t.total_cost || 0), 0)

      const totalFuelLiters = fuelings.reduce((s, f) => s + Number(f.volume_liters || 0), 0)
      const totalFuelCost = fuelings.reduce((s, f) => s + Number(f.total_sum || 0), 0)
      const totalMaintCost = maintenance.reduce((s, m) => s + Number(m.cost || 0), 0)

      let waybillDistTotal = 0
      let burnedTotal = 0
      let burnedDistTotal = 0

      waybillMap.forEach((wb, tripId) => {
        if (wb.odometer_end !== null && wb.odometer_end !== undefined) {
          const dist = wb.odometer_end - wb.odometer_start
          waybillDistTotal += dist
          if (wb.fuel_end_liters !== null && wb.fuel_end_liters !== undefined && dist > 0) {
            const tripRefuel = (fuelingsByTrip.get(tripId) || []).reduce(
              (s, f) => s + Number(f.volume_liters || 0),
              0
            )
            const spent = Number(wb.fuel_start_liters) + tripRefuel - Number(wb.fuel_end_liters)
            if (spent > 0) {
              burnedTotal += spent
              burnedDistTotal += dist
            }
          }
        }
      })

      const actualRate =
        burnedDistTotal > 0
          ? (burnedTotal / burnedDistTotal) * 100
          : waybillDistTotal > 0
            ? (totalFuelLiters / waybillDistTotal) * 100
            : null
      const baseRate = model ? Number(model.base_fuel_consumption) : null
      const rateDiff = actualRate !== null && baseRate !== null ? actualRate - baseRate : null

      // Статус ТО
      const maintAsc = [...maintenance].sort(
        (a, b) => new Date(a.service_date) - new Date(b.service_date) || a.mileage_at_service - b.mileage_at_service
      )
      const lastMaint = maintAsc.length > 0 ? maintAsc[maintAsc.length - 1] : null
      const kmSinceMaint = lastMaint ? Math.max(0, vehicle.mileage - lastMaint.mileage_at_service) : null
      const daysSinceMaint = lastMaint
        ? Math.max(0, Math.floor((Date.now() - new Date(lastMaint.service_date).getTime()) / 86400000))
        : null

      let maintStatus = { label: 'Нет записей ТО', badge: 'text-bg-secondary' }
      if (lastMaint && model) {
        const kmRatio = kmSinceMaint / model.service_interval_km
        const dayRatio = daysSinceMaint / model.service_interval_days
        const worst = Math.max(kmRatio, dayRatio)
        if (worst >= 1) maintStatus = { label: 'ТО просрочено', badge: 'text-bg-danger' }
        else if (worst >= 0.85) maintStatus = { label: 'Скоро ТО', badge: 'text-bg-warning' }
        else maintStatus = { label: 'ТО в норме', badge: 'text-bg-success' }
      }

      document.getElementById('page-title').textContent = `Карточка ТС — ${vehicle.plate_number}`

      const cardState = {
        tab: initialTab,
        timelineFilter: 'all',
        timelinePage: 1,
        tripsPage: 1,
      }

      const rateDiffHtml =
        rateDiff === null
          ? ''
          : `<span class="badge ${rateDiff > 1.5 ? 'text-bg-danger' : rateDiff < -1.5 ? 'text-bg-success' : 'text-bg-light border text-dark'} ms-1">
               ${rateDiff >= 0 ? '+' : ''}${UI.formatNumber(rateDiff)}
             </span>`

      content.innerHTML = `
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <div class="d-flex flex-wrap align-items-center gap-2">
            <button id="btn-back-fleet" class="btn btn-outline-secondary btn-sm">
              <i class="bi bi-arrow-left me-1"></i>К списку автопарка
            </button>
            <span class="badge text-bg-dark font-monospace fs-6 px-3 py-2">${UI.escape(vehicle.plate_number)}</span>
            <span class="fw-bold fs-5">${UI.escape(model ? model.model_name : `Модель #${vehicle.model_id}`)}</span>
            <span class="badge ${maintStatus.badge}">${maintStatus.label}</span>
          </div>
          ${
            canEdit
              ? `<div class="d-flex flex-wrap gap-2">
                   <button id="btn-card-add-maint" class="btn btn-outline-primary btn-sm">
                     <i class="bi bi-wrench-adjustable me-1"></i>+ Запись ТО
                   </button>
                   <button id="btn-card-add-fuel" class="btn btn-outline-primary btn-sm">
                     <i class="bi bi-fuel-pump me-1"></i>+ Заправка
                   </button>
                   <button id="btn-card-edit-veh" class="btn btn-outline-secondary btn-sm">
                     <i class="bi bi-pencil me-1"></i>Изменить ТС
                   </button>
                 </div>`
              : ''
          }
        </div>

        ${
          model
            ? `<div class="panel-card py-2 px-3 mb-3 d-flex flex-wrap gap-4 small text-secondary">
                 <div><i class="bi bi-box-seam me-1"></i>Грузоподъёмность: <strong class="text-dark">${UI.formatNumber(model.capacity_kg)} кг</strong></div>
                 <div><i class="bi bi-fuel-pump me-1"></i>Базовая норма: <strong class="text-dark">${UI.formatNumber(model.base_fuel_consumption)} л/100 км</strong></div>
                 <div><i class="bi bi-calendar-check me-1"></i>Регламент ТО: <strong class="text-dark">каждые ${UI.formatNumber(model.service_interval_km)} км или ${model.service_interval_days} дн.</strong></div>
               </div>`
            : ''
        }

        <div class="row g-3 mb-4">
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Текущий пробег</div>
              <div class="kpi-value">${UI.formatNumber(vehicle.mileage)} км</div>
              <div class="small text-secondary mt-1">
                ${
                  lastMaint
                    ? `С последнего ТО: <strong>${UI.formatNumber(kmSinceMaint)} км</strong> / ${daysSinceMaint} дн.`
                    : 'Обслуживаний ещё не было'
                }
              </div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Выручка (выполненные)</div>
              <div class="kpi-value text-primary">${UI.formatMoney(totalRevenue)}</div>
              <div class="small text-secondary mt-1">
                Выполнено: <strong>${completedTrips.length}</strong> · ПЛ: <strong>${UI.formatNumber(waybillDistTotal)} км</strong>
                ${
                  activeTrips.length > 0
                    ? `<div class="text-warning-emphasis">В пути: ${activeTrips.length} (план ${UI.formatMoney(pendingRevenue)})</div>`
                    : ''
                }
              </div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Факт. расход (л/100 км)</div>
              <div class="kpi-value d-flex align-items-center">
                ${actualRate !== null ? `${UI.formatNumber(actualRate)} л` : '—'}
                ${rateDiffHtml}
              </div>
              <div class="small text-secondary mt-1">
                Заправлено: <strong>${UI.formatNumber(totalFuelLiters)} л</strong> (${UI.formatMoney(totalFuelCost)})
              </div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Затраты на ТО и ремонты</div>
              <div class="kpi-value">${UI.formatMoney(totalMaintCost)}</div>
              <div class="small text-secondary mt-1">
                Записей: <strong>${maintenance.length}</strong>${lastMaint ? ` · Последнее: ${UI.formatDate(lastMaint.service_date)}` : ''}
              </div>
            </div>
          </div>
        </div>

        <ul class="nav nav-tabs mb-3" id="vcard-tabs">
          <li class="nav-item">
            <button class="nav-link ${cardState.tab === 'timeline' ? 'active' : ''}" data-vtab="timeline">
              <i class="bi bi-clock-history me-1"></i>Единая хронология
            </button>
          </li>
          <li class="nav-item">
            <button class="nav-link ${cardState.tab === 'trips' ? 'active' : ''}" data-vtab="trips">
              <i class="bi bi-signpost-split me-1"></i>Рейсы и путевые листы (${trips.length})
            </button>
          </li>
          <li class="nav-item">
            <button class="nav-link ${cardState.tab === 'fuelings' ? 'active' : ''}" data-vtab="fuelings">
              <i class="bi bi-fuel-pump me-1"></i>Заправки (${fuelings.length})
            </button>
          </li>
          <li class="nav-item">
            <button class="nav-link ${cardState.tab === 'maintenance' ? 'active' : ''}" data-vtab="maintenance">
              <i class="bi bi-wrench-adjustable me-1"></i>Техобслуживание (${maintenance.length})
            </button>
          </li>
        </ul>
        <div id="vcard-tab-body"></div>
      `

      document.getElementById('btn-back-fleet').addEventListener('click', () => {
        renderMainShell()
        renderActiveTab()
      })

      if (canEdit) {
        document.getElementById('btn-card-edit-veh').addEventListener('click', () => {
          UI.openFormModal({
            title: `Редактировать ТС ${vehicle.plate_number}`,
            fields: vehicleFields(),
            values: vehicle,
            onSubmit: async (payload) => {
              await Api.request(`/api/fleet/vehicles/${vehicle.id}`, {
                method: 'PATCH',
                body: JSON.stringify(payload),
              })
              UI.toast('Данные ТС обновлены')
              openVehicleCard(vehicle.id, cardState.tab)
            },
          })
        })

        document.getElementById('btn-card-add-maint').addEventListener('click', () => {
          UI.openFormModal({
            title: `Добавить ТО для ${vehicle.plate_number}`,
            submitLabel: 'Создать',
            fields: [
              { name: 'service_date', label: 'Дата обслуживания', type: 'date', required: true, col: 'col-md-6', defaultValue: UI.todayInput() },
              { name: 'mileage_at_service', label: 'Пробег (км)', type: 'number', required: true, min: 0, col: 'col-md-6', defaultValue: vehicle.mileage },
              { name: 'cost', label: 'Стоимость (руб.)', type: 'number', required: true, min: 0, step: '0.01', col: 'col-md-6' },
              { name: 'description', label: 'Описание работ', type: 'textarea', required: true, rows: 3 },
            ],
            onSubmit: async (payload) => {
              await Api.request('/api/fleet/maintenance', {
                method: 'POST',
                body: JSON.stringify({ ...payload, vehicle_id: vehicle.id }),
              })
              UI.toast('Запись о ТО добавлена')
              openVehicleCard(vehicle.id, 'maintenance')
            },
          })
        })

        document.getElementById('btn-card-add-fuel').addEventListener('click', () => {
          UI.openFormModal({
            title: `Добавить заправку для ${vehicle.plate_number}`,
            size: 'modal-lg',
            submitLabel: 'Создать',
            fields: [
              { name: 'fueling_date', label: 'Дата и время', type: 'datetime-local', required: true, col: 'col-md-6', defaultValue: UI.nowDateTimeInput() },
              { name: 'trip_id', label: 'ID рейса (необязательно)', type: 'number', min: 1, col: 'col-md-6' },
              { name: 'odometer_km', label: 'Одометр (км)', type: 'number', required: true, min: 0, col: 'col-md-4', defaultValue: vehicle.mileage },
              { name: 'volume_liters', label: 'Объём (л)', type: 'number', required: true, min: 0.01, step: '0.01', col: 'col-md-4' },
              { name: 'total_sum', label: 'Сумма (руб.)', type: 'number', required: true, min: 0, step: '0.01', col: 'col-md-4' },
            ],
            onSubmit: async (payload) => {
              await Api.request('/api/fleet/fuelings', {
                method: 'POST',
                body: JSON.stringify({ ...payload, vehicle_id: vehicle.id }),
              })
              UI.toast('Заправка добавлена')
              openVehicleCard(vehicle.id, 'fuelings')
            },
          })
        })
      }

      content.querySelectorAll('#vcard-tabs .nav-link').forEach((btn) => {
        btn.addEventListener('click', () => {
          cardState.tab = btn.dataset.vtab
          content.querySelectorAll('#vcard-tabs .nav-link').forEach((b) =>
            b.classList.toggle('active', b === btn)
          )
          renderCardTab()
        })
      })

      // Собираем единую ленту событий (Рейсы + Заправки + ТО) для быстрой сверки пробега
      const allEvents = []
      trips.forEach((t) => {
        const wb = waybillMap.get(t.id)
        const route = routesMap.get(t.route_id)
        const driverName = driversMap.get(t.driver_id) || `Водитель #${t.driver_id}`
        const isInProgress = !t.arrival_time
        const dist = wb && wb.odometer_end !== null ? wb.odometer_end - wb.odometer_start : null
        allEvents.push({
          type: 'trip',
          ts: new Date(t.departure_time).getTime(),
          dateText: UI.formatDateTime(t.departure_time),
          odoSort: wb ? (wb.odometer_end ?? wb.odometer_start) : -1,
          odoHtml: wb
            ? `${UI.formatNumber(wb.odometer_start)} → ${wb.odometer_end !== null ? UI.formatNumber(wb.odometer_end) : 'в пути'} км${dist !== null ? ` <span class="text-secondary">(+${UI.formatNumber(dist)})</span>` : ''}`
            : '<span class="text-secondary">—</span>',
          badge: isInProgress
            ? '<span class="badge text-bg-warning">В пути</span>'
            : '<span class="badge text-bg-primary">Рейс</span>',
          details: `<strong>${UI.escape(route ? route.name : `Маршрут #${t.route_id}`)}</strong> · ${UI.escape(driverName)}${wb ? ` · <span class="font-monospace">${UI.escape(wb.waybill_number)}</span>` : ''}`,
          amountHtml: isInProgress
            ? `<span class="text-secondary" title="Договорная стоимость (рейс ещё не завершён)">план ${UI.formatMoney(t.total_cost)}</span>`
            : `<span class="text-success fw-semibold">+${UI.formatMoney(t.total_cost)}</span>`,
        })
      })
      fuelings.forEach((f) => {
        allEvents.push({
          type: 'fuel',
          ts: new Date(f.fueling_date).getTime(),
          dateText: UI.formatDateTime(f.fueling_date),
          odoSort: f.odometer_km,
          odoHtml: `${UI.formatNumber(f.odometer_km)} км`,
          badge: '<span class="badge text-bg-info">Заправка</span>',
          details: `Заправлено <strong>${UI.formatNumber(f.volume_liters)} л</strong>${f.trip_id ? ` (в рейсе #${f.trip_id})` : ' (вне рейса)'}`,
          amountHtml: `<span class="text-danger fw-semibold">−${UI.formatMoney(f.total_sum)}</span>`,
        })
      })
      maintenance.forEach((m) => {
        allEvents.push({
          type: 'maint',
          ts: new Date(`${m.service_date}T12:00:00Z`).getTime(),
          dateText: UI.formatDate(m.service_date),
          odoSort: m.mileage_at_service,
          odoHtml: `<strong>${UI.formatNumber(m.mileage_at_service)} км</strong>`,
          badge: '<span class="badge text-bg-secondary">ТО / Ремонт</span>',
          details: UI.escape(m.description),
          amountHtml: `<span class="text-danger fw-semibold">−${UI.formatMoney(m.cost)}</span>`,
        })
      })
      allEvents.sort((a, b) => b.ts - a.ts || b.odoSort - a.odoSort)

      function renderTimelineTab() {
        const wrap = document.getElementById('vcard-tab-body')
        const filtered =
          cardState.timelineFilter === 'all'
            ? allEvents
            : allEvents.filter((e) => e.type === cardState.timelineFilter)
        const pageSize = 20
        const start = (cardState.timelinePage - 1) * pageSize
        const slice = filtered.slice(start, start + pageSize)

        wrap.innerHTML = `
          <div class="panel-card">
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
              <div class="btn-group btn-group-sm" id="tl-filters">
                <button class="btn ${cardState.timelineFilter === 'all' ? 'btn-primary' : 'btn-outline-secondary'}" data-f="all">Все (${allEvents.length})</button>
                <button class="btn ${cardState.timelineFilter === 'trip' ? 'btn-primary' : 'btn-outline-secondary'}" data-f="trip">Рейсы (${trips.length})</button>
                <button class="btn ${cardState.timelineFilter === 'fuel' ? 'btn-primary' : 'btn-outline-secondary'}" data-f="fuel">Заправки (${fuelings.length})</button>
                <button class="btn ${cardState.timelineFilter === 'maint' ? 'btn-primary' : 'btn-outline-secondary'}" data-f="maint">ТО (${maintenance.length})</button>
              </div>
              <div class="small text-secondary">События отсортированы от новых к старым для быстрой сверки пробега</div>
            </div>
            ${
              slice.length === 0
                ? '<div class="text-secondary text-center py-4">Событий нет</div>'
                : `<div class="table-responsive">
                     <table class="table table-hover align-middle mb-0">
                       <thead>
                         <tr>
                           <th>Дата</th>
                           <th>Тип</th>
                           <th class="text-end">Пробег</th>
                           <th>Подробности</th>
                           <th class="text-end">Сумма</th>
                         </tr>
                       </thead>
                       <tbody>
                         ${slice
                           .map(
                             (ev) => `
                           <tr>
                             <td class="text-nowrap small">${ev.dateText}</td>
                             <td class="text-nowrap">${ev.badge}</td>
                             <td class="text-end text-nowrap">${ev.odoHtml}</td>
                             <td class="small">${ev.details}</td>
                             <td class="text-end text-nowrap">${ev.amountHtml}</td>
                           </tr>
                         `
                           )
                           .join('')}
                       </tbody>
                     </table>
                   </div>`
            }
          </div>
        `

        wrap.querySelectorAll('#tl-filters button').forEach((btn) => {
          btn.addEventListener('click', () => {
            cardState.timelineFilter = btn.dataset.f
            cardState.timelinePage = 1
            renderTimelineTab()
          })
        })

        if (filtered.length > pageSize) {
          wrap.querySelector('.panel-card').appendChild(
            UI.renderPagination({
              total: filtered.length,
              page: cardState.timelinePage,
              pageSize,
              onChange: (p) => {
                cardState.timelinePage = p
                renderTimelineTab()
              },
            })
          )
        }
      }

      function renderCardTripsTab() {
        const wrap = document.getElementById('vcard-tab-body')
        const pageSize = 15
        const start = (cardState.tripsPage - 1) * pageSize
        const slice = trips.slice(start, start + pageSize)

        if (slice.length === 0) {
          wrap.innerHTML = `<div class="panel-card text-secondary text-center py-4">По этому автомобилю ещё нет рейсов</div>`
          return
        }

        wrap.innerHTML = `
          <div class="panel-card">
            <div class="table-responsive">
              <table class="table table-hover align-middle mb-0">
                <thead>
                  <tr>
                    <th>Рейс / ПЛ</th>
                    <th>Маршрут и водитель</th>
                    <th>Время</th>
                    <th class="text-end">Одометр и пробег</th>
                    <th class="text-end">Топливный баланс</th>
                    <th class="text-end">Стоимость</th>
                  </tr>
                </thead>
                <tbody>
                  ${slice
                    .map((t) => {
                      const wb = waybillMap.get(t.id)
                      const route = routesMap.get(t.route_id)
                      const driverName = driversMap.get(t.driver_id) || `Водитель #${t.driver_id}`
                      const tariffName = tariffsMap.get(t.tariff_id) || `Тариф #${t.tariff_id}`
                      const tFuel = fuelingsByTrip.get(t.id) || []
                      const fueledLiters = tFuel.reduce((s, f) => s + Number(f.volume_liters || 0), 0)
                      const isInProgress = !t.arrival_time

                      let odoHtml = '<span class="text-secondary">—</span>'
                      let fuelHtml = '<span class="text-secondary">—</span>'
                      if (wb) {
                        const dist = wb.odometer_end !== null ? wb.odometer_end - wb.odometer_start : null
                        odoHtml = `
                          <div class="small">${UI.formatNumber(wb.odometer_start)} → ${wb.odometer_end !== null ? UI.formatNumber(wb.odometer_end) : '—'} км</div>
                          <div class="fw-semibold small">${dist !== null ? `+${UI.formatNumber(dist)} км` : '<span class="badge text-bg-warning">В пути</span>'}</div>
                        `

                        const spent =
                          wb.fuel_end_liters !== null
                            ? Number(wb.fuel_start_liters) + fueledLiters - Number(wb.fuel_end_liters)
                            : null
                        const rate = spent !== null && dist > 0 ? (spent / dist) * 100 : null
                        fuelHtml = `
                          <div class="small">
                            ${UI.formatNumber(wb.fuel_start_liters)} л
                            ${fueledLiters > 0 ? `<span class="text-primary">+ ${UI.formatNumber(fueledLiters)}</span>` : ''}
                            → ${wb.fuel_end_liters !== null ? `${UI.formatNumber(wb.fuel_end_liters)} л` : '—'}
                          </div>
                          ${
                            spent !== null
                              ? `<div class="text-secondary" style="font-size: 12px">Расход: <strong>${UI.formatNumber(spent)} л</strong>${rate !== null ? ` (${UI.formatNumber(rate)} л/100)` : ''}</div>`
                              : ''
                          }
                        `
                      }

                      const costHtml = isInProgress
                        ? `<div class="text-secondary">${UI.formatMoney(t.total_cost)}</div>
                           <div class="text-warning-emphasis" style="font-size: 11px">план (в пути)</div>`
                        : `<span class="fw-semibold">${UI.formatMoney(t.total_cost)}</span>`

                      return `
                        <tr>
                          <td class="text-nowrap">
                            <div class="fw-semibold">#${t.id}</div>
                            <div class="font-monospace text-secondary" style="font-size: 12px">${wb ? UI.escape(wb.waybill_number) : 'Без ПЛ'}</div>
                          </td>
                          <td>
                            <div class="small fw-medium">${UI.escape(route ? route.name : `Маршрут #${t.route_id}`)}</div>
                            <div class="text-secondary" style="font-size: 12px">${UI.escape(driverName)} · ${UI.escape(tariffName)}</div>
                          </td>
                          <td class="small text-nowrap">
                            <div>${UI.formatDateTime(t.departure_time)}</div>
                            <div class="text-secondary">${t.arrival_time ? UI.formatDateTime(t.arrival_time) : '<span class="badge text-bg-warning">В пути</span>'}</div>
                          </td>
                          <td class="text-end text-nowrap">${odoHtml}</td>
                          <td class="text-end text-nowrap">${fuelHtml}</td>
                          <td class="text-end text-nowrap">${costHtml}</td>
                        </tr>
                      `
                    })
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>
        `

        if (trips.length > pageSize) {
          wrap.querySelector('.panel-card').appendChild(
            UI.renderPagination({
              total: trips.length,
              page: cardState.tripsPage,
              pageSize,
              onChange: (p) => {
                cardState.tripsPage = p
                renderCardTripsTab()
              },
            })
          )
        }
      }

      function renderCardFuelingsTab() {
        const wrap = document.getElementById('vcard-tab-body')
        if (fuelings.length === 0) {
          wrap.innerHTML = `<div class="panel-card text-secondary text-center py-4">Заправок по этому автомобилю нет</div>`
          return
        }

        const sorted = [...fuelings].sort((a, b) => new Date(b.fueling_date) - new Date(a.fueling_date))
        wrap.innerHTML = `
          <div class="panel-card">
            <div class="table-responsive">
              <table class="table table-hover align-middle mb-0">
                <thead>
                  <tr>
                    <th>Дата и время</th>
                    <th>Рейс</th>
                    <th class="text-end">Одометр</th>
                    <th class="text-end">Объём</th>
                    <th class="text-end">Цена за литр</th>
                    <th class="text-end">Сумма</th>
                  </tr>
                </thead>
                <tbody>
                  ${sorted
                    .map((f) => {
                      const pricePerL = Number(f.volume_liters) > 0 ? Number(f.total_sum) / Number(f.volume_liters) : 0
                      return `
                        <tr>
                          <td class="text-nowrap">${UI.formatDateTime(f.fueling_date)}</td>
                          <td>${f.trip_id ? `<span class="badge text-bg-light border text-dark">Рейс #${f.trip_id}</span>` : '<span class="text-secondary">—</span>'}</td>
                          <td class="text-end text-nowrap">${UI.formatNumber(f.odometer_km)} км</td>
                          <td class="text-end text-nowrap">${UI.formatNumber(f.volume_liters)} л</td>
                          <td class="text-end text-nowrap text-secondary">${UI.formatMoney(pricePerL)}</td>
                          <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(f.total_sum)}</td>
                        </tr>
                      `
                    })
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>
        `
      }

      function renderCardMaintTab() {
        const wrap = document.getElementById('vcard-tab-body')
        if (maintAsc.length === 0) {
          wrap.innerHTML = `<div class="panel-card text-secondary text-center py-4">Записей о техобслуживании нет</div>`
          return
        }

        const withDeltas = maintAsc.map((m, idx) => {
          if (idx === 0) return { ...m, deltaKm: null, deltaDays: null }
          const prev = maintAsc[idx - 1]
          const deltaKm = m.mileage_at_service - prev.mileage_at_service
          const deltaDays = Math.round((new Date(m.service_date) - new Date(prev.service_date)) / 86400000)
          return { ...m, deltaKm, deltaDays }
        })
        withDeltas.reverse()

        wrap.innerHTML = `
          <div class="panel-card">
            <div class="table-responsive">
              <table class="table table-hover align-middle mb-0">
                <thead>
                  <tr>
                    <th>Дата ТО</th>
                    <th class="text-end">Пробег</th>
                    <th class="text-end">Интервал от пред. ТО</th>
                    <th>Описание работ</th>
                    <th class="text-end">Стоимость</th>
                  </tr>
                </thead>
                <tbody>
                  ${withDeltas
                    .map(
                      (m) => `
                    <tr>
                      <td class="text-nowrap">${UI.formatDate(m.service_date)}</td>
                      <td class="text-end text-nowrap fw-semibold">${UI.formatNumber(m.mileage_at_service)} км</td>
                      <td class="text-end text-nowrap small text-secondary">
                        ${m.deltaKm !== null ? `+${UI.formatNumber(m.deltaKm)} км · ${m.deltaDays} дн.` : 'Первая запись'}
                      </td>
                      <td>${UI.escape(m.description)}</td>
                      <td class="text-end fw-semibold text-nowrap">${UI.formatMoney(m.cost)}</td>
                    </tr>
                  `
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          </div>
        `
      }

      function renderCardTab() {
        if (cardState.tab === 'timeline') renderTimelineTab()
        else if (cardState.tab === 'trips') renderCardTripsTab()
        else if (cardState.tab === 'fuelings') renderCardFuelingsTab()
        else renderCardMaintTab()
      }

      renderCardTab()
    } catch (err) {
      content.innerHTML = `
        <div class="mb-3">
          <button id="btn-back-fleet-err" class="btn btn-outline-secondary btn-sm">
            <i class="bi bi-arrow-left me-1"></i>К списку автопарка
          </button>
        </div>
        ${UI.errorHtml(err.message)}
      `
      document.getElementById('btn-back-fleet-err').addEventListener('click', () => {
        renderMainShell()
        renderActiveTab()
      })
    }
  }

  // =========================================================================
  // СПИСОК ТРАНСПОРТНЫХ СРЕДСТВ
  // =========================================================================
  async function renderVehiclesTab() {
    const body = document.getElementById('fleet-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="v-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 210px"
              id="v-search-q"
              placeholder="Поиск по госномеру..."
              value="${UI.escape(state.vQuery)}"
            />
            <select class="form-select form-select-sm" style="width: 230px" id="v-filter-model">
              <option value="">Все модели</option>
              ${state.modelsCache
                .map(
                  (m) =>
                    `<option value="${m.id}" ${String(m.id) === String(state.vModelId) ? 'selected' : ''}>${UI.escape(m.model_name)}</option>`
                )
                .join('')}
            </select>
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-vehicle" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить ТС
                 </button>`
              : ''
          }
        </div>
        <div id="v-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('v-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.vQuery = document.getElementById('v-search-q').value.trim()
      state.vModelId = document.getElementById('v-filter-model').value
      state.vPage = 1
      loadVehiclesTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-vehicle').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить транспортное средство',
          fields: vehicleFields(),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/fleet/vehicles', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Транспортное средство добавлено')
            loadVehiclesTable()
          },
        })
      })
    }

    loadVehiclesTable()
  }

  async function loadVehiclesTable() {
    const wrap = document.getElementById('v-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.vQuery,
        model_id: state.vModelId,
        page: state.vPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/fleet/vehicles${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Транспортные средства не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Госномер</th>
                <th>Модель</th>
                <th class="text-end">Грузоподъёмность</th>
                <th class="text-end">Базовый расход</th>
                <th class="text-end">Пробег</th>
                <th class="text-end">Действия</th>
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (v) => `
                <tr>
                  <td class="text-secondary">${v.id}</td>
                  <td>
                    <button
                      type="button"
                      class="btn btn-link p-0 text-decoration-none"
                      data-open-card="${v.id}"
                      title="Открыть полную карточку автомобиля"
                    >
                      <span class="badge text-bg-light border border-primary-subtle text-primary font-monospace fs-6">
                        ${UI.escape(v.plate_number)}
                      </span>
                    </button>
                  </td>
                  <td class="fw-medium">${UI.escape(v.model?.model_name || `Модель #${v.model_id}`)}</td>
                  <td class="text-end">${v.model ? `${UI.formatNumber(v.model.capacity_kg)} кг` : '—'}</td>
                  <td class="text-end">${v.model ? `${UI.formatNumber(v.model.base_fuel_consumption)} л/100км` : '—'}</td>
                  <td class="text-end fw-semibold">${UI.formatNumber(v.mileage)} км</td>
                  <td class="text-end text-nowrap">
                    <button class="btn btn-outline-primary btn-sm me-1" data-open-card="${v.id}" title="Полная карточка автомобиля">
                      <i class="bi bi-eye me-1"></i>Карточка
                    </button>
                    ${
                      canEdit
                        ? `<button class="btn btn-outline-secondary btn-sm me-1" data-edit="${v.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${v.id}" title="Удалить">
                             <i class="bi bi-trash"></i>
                           </button>`
                        : ''
                    }
                  </td>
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
            state.vPage = nextPage
            loadVehiclesTable()
          },
        })
      )

      wrap.querySelectorAll('[data-open-card]').forEach((btn) => {
        btn.addEventListener('click', () => openVehicleCard(Number(btn.dataset.openCard)))
      })

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать ТС ${item.plate_number}`,
              fields: vehicleFields(),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/fleet/vehicles/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Данные ТС обновлены')
                loadVehiclesTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить ТС ${item.plate_number}?`)) return
            try {
              await Api.request(`/api/fleet/vehicles/${item.id}`, { method: 'DELETE' })
              UI.toast('ТС удалено', 'warning')
              loadVehiclesTable()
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
  // МОДЕЛИ ТС
  // =========================================================================
  async function renderModelsTab() {
    const body = document.getElementById('fleet-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="m-filter-form" class="d-flex align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 240px"
              id="m-search-q"
              placeholder="Поиск по названию модели..."
              value="${UI.escape(state.mQuery)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-model" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить модель
                 </button>`
              : ''
          }
        </div>
        <div id="m-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('m-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.mQuery = document.getElementById('m-search-q').value.trim()
      state.mPage = 1
      loadModelsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-model').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить модель ТС',
          fields: modelFields(),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/fleet/vehicle-models', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Модель ТС добавлена')
            await refreshModelsCache()
            loadModelsTable()
          },
        })
      })
    }

    loadModelsTable()
  }

  async function loadModelsTable() {
    const wrap = document.getElementById('m-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.mQuery,
        page: state.mPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/fleet/vehicle-models${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Модели не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Название модели</th>
                <th class="text-end">Грузоподъёмность</th>
                <th class="text-end">Базовый расход</th>
                <th class="text-end">Интервал ТО (км)</th>
                <th class="text-end">Интервал ТО (дн.)</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (m) => `
                <tr>
                  <td class="text-secondary">${m.id}</td>
                  <td class="fw-medium">${UI.escape(m.model_name)}</td>
                  <td class="text-end">${UI.formatNumber(m.capacity_kg)} кг</td>
                  <td class="text-end">${UI.formatNumber(m.base_fuel_consumption)} л/100км</td>
                  <td class="text-end">${UI.formatNumber(m.service_interval_km)} км</td>
                  <td class="text-end">${m.service_interval_days} дн.</td>
                  ${
                    canEdit
                      ? `<td class="text-end text-nowrap">
                           <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${m.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${m.id}" title="Удалить">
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
            state.mPage = nextPage
            loadModelsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать модель «${item.model_name}»`,
              fields: modelFields(),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/fleet/vehicle-models/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Модель обновлена')
                await refreshModelsCache()
                loadModelsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить модель «${item.model_name}»?`)) return
            try {
              await Api.request(`/api/fleet/vehicle-models/${item.id}`, { method: 'DELETE' })
              UI.toast('Модель удалена', 'warning')
              await refreshModelsCache()
              loadModelsTable()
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
    if (state.tab === 'vehicles') renderVehiclesTab()
    else renderModelsTab()
  }

  try {
    await refreshModelsCache()
    renderMainShell()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}


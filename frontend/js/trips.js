window.Pages = window.Pages || {}

window.Pages.trips = async function renderTripsPage() {
  const content = document.getElementById('page-content')
  const canEdit = ['admin', 'dispatcher'].includes(Api.getUser()?.role)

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
              label: 'Груз: описание (необязательно, можно добавить позже)',
              type: 'text',
              placeholder: 'Стройматериалы, 12 паллет',
            },
            {
              name: 'cargo_weight',
              label: 'Вес груза (кг)',
              type: 'number',
              min: 0.01,
              step: '0.01',
              col: 'col-md-6',
            },
            {
              name: 'cargo_volume',
              label: 'Объём груза (м³)',
              type: 'number',
              min: 0.01,
              step: '0.01',
              col: 'col-md-6',
            },
          ],
          onSubmit: async (raw) => {
            const cargos = []
            if (raw.cargo_desc) {
              if (!raw.cargo_weight || !raw.cargo_volume) {
                throw new Error('Для груза укажите вес (кг) и объём (м³)')
              }
              cargos.push({
                description: raw.cargo_desc,
                weight_kg: raw.cargo_weight,
                volume_m3: raw.cargo_volume,
              })
            }
            await Api.request('/api/requests', {
              method: 'POST',
              body: JSON.stringify({
                client_id: raw.client_id,
                request_date: raw.request_date,
                status: raw.status,
                cargos,
              }),
            })
            UI.toast('Заявка создана')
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
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 120px"
              id="t-filter-req"
              min="1"
              placeholder="ID заявки"
              value="${UI.escape(state.tReqId)}"
            />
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
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-trip" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Назначить рейс
                 </button>`
              : ''
          }
        </div>
        <div id="t-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('t-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.tReqId = document.getElementById('t-filter-req').value.trim()
      state.tVehicleId = document.getElementById('t-filter-vehicle').value
      state.tDriverId = document.getElementById('t-filter-driver').value
      state.tPage = 1
      loadTripsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-trip').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Создать рейс',
          size: 'modal-lg',
          fields: tripFields(false),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/trips', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Рейс создан')
            loadTripsTable()
          },
        })
      })
    }

    loadTripsTable()
  }

  async function loadTripsTable() {
    const wrap = document.getElementById('t-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        request_id: state.tReqId,
        vehicle_id: state.tVehicleId,
        driver_id: state.tDriverId,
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
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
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
                        canEdit
                          ? `<td class="text-end text-nowrap">
                               <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${t.id}" title="Редактировать">
                                 <i class="bi bi-pencil"></i>
                               </button>
                               <button class="btn btn-outline-danger btn-sm" data-del="${t.id}" title="Удалить">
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
            state.tPage = nextPage
            loadTripsTable()
          },
        })
      )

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
          ${
            canEdit
              ? `<button id="btn-add-waybill" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Выписать путевой лист
                 </button>`
              : ''
          }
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

    if (canEdit) {
      document.getElementById('btn-add-waybill').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Выписать путевой лист',
          size: 'modal-lg',
          fields: waybillFields(false),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/waybills', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Путевой лист создан')
            loadWaybillsTable()
          },
        })
      })
    }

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
                  const dist =
                    w.odometer_end !== null && w.odometer_end !== undefined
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
                               <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${w.id}" title="Закрыть / редактировать">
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

window.Pages = window.Pages || {}

window.Pages.maintenance = async function renderMaintenancePage() {
  const content = document.getElementById('page-content')

  const state = {
    tab: 'service',
    vehicles: [],
    vehicleMap: new Map(),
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
        <button class="nav-link active" data-tab="service">
          <i class="bi bi-wrench-adjustable me-1"></i>Техобслуживание (ТО)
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

  async function loadVehiclesList() {
    const res = await Api.request('/api/fleet/vehicles?page=1&page_size=100')
    state.vehicles = res.items || []
    state.vehicleMap = new Map(
      state.vehicles.map((v) => [
        v.id,
        `${v.plate_number}${v.model ? ` (${v.model.model_name})` : ''}`,
      ])
    )
  }

  function vehicleLabel(id) {
    return state.vehicleMap.get(id) || `ТС #${id}`
  }

  function vehicleOptions() {
    return state.vehicles.map((v) => ({
      value: v.id,
      label: vehicleLabel(v.id),
    }))
  }

  function serviceFields(isEdit = false) {
    const fields = []
    if (!isEdit) {
      fields.push({
        name: 'vehicle_id',
        label: 'Транспортное средство',
        type: 'select',
        valueType: 'number',
        required: true,
        options: vehicleOptions(),
      })
    }
    fields.push(
      {
        name: 'service_date',
        label: 'Дата обслуживания',
        type: 'date',
        required: true,
        col: 'col-md-6',
        defaultValue: UI.todayInput(),
      },
      {
        name: 'mileage_at_service',
        label: 'Пробег на момент ТО (км)',
        type: 'number',
        required: true,
        min: 0,
        col: 'col-md-6',
      },
      {
        name: 'cost',
        label: 'Стоимость работ (руб.)',
        type: 'number',
        required: true,
        min: 0,
        step: '0.01',
        col: 'col-md-6',
      },
      {
        name: 'description',
        label: 'Описание работ',
        type: 'textarea',
        required: true,
        rows: 3,
        placeholder: 'Замена масла, фильтров, диагностика тормозной системы...',
      }
    )
    return fields
  }

  function fuelingFields(isEdit = false) {
    const fields = []
    if (!isEdit) {
      fields.push({
        name: 'vehicle_id',
        label: 'Транспортное средство',
        type: 'select',
        valueType: 'number',
        required: true,
        options: vehicleOptions(),
      })
    }
    fields.push(
      {
        name: 'fueling_date',
        label: 'Дата и время заправки',
        type: 'datetime-local',
        required: true,
        col: 'col-md-6',
        defaultValue: UI.nowDateTimeInput(),
      },
      {
        name: 'trip_id',
        label: 'ID рейса (необязательно)',
        type: 'number',
        min: 1,
        col: 'col-md-6',
        placeholder: 'Пусто, если вне рейса',
      },
      {
        name: 'odometer_km',
        label: 'Показания одометра (км)',
        type: 'number',
        required: true,
        min: 0,
        col: 'col-md-4',
      },
      {
        name: 'volume_liters',
        label: 'Объём (л)',
        type: 'number',
        required: true,
        min: 0.01,
        step: '0.01',
        col: 'col-md-4',
      },
      {
        name: 'total_sum',
        label: 'Сумма (руб.)',
        type: 'number',
        required: true,
        min: 0,
        step: '0.01',
        col: 'col-md-4',
      }
    )
    return fields
  }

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
          <button id="btn-add-service" class="btn btn-primary btn-sm">
            <i class="bi bi-plus-lg me-1"></i>Добавить запись ТО
          </button>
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

    document.getElementById('btn-add-service').addEventListener('click', () => {
      UI.openFormModal({
        title: 'Добавить запись о ТО',
        fields: serviceFields(false),
        submitLabel: 'Создать',
        onSubmit: async (payload) => {
          await Api.request('/api/fleet/maintenance', {
            method: 'POST',
            body: JSON.stringify(payload),
          })
          UI.toast('Запись о ТО добавлена')
          loadServiceTable()
        },
      })
    })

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
                <th class="text-end">Действия</th>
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
                  <td class="text-end text-nowrap">
                    <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${r.id}" title="Редактировать">
                      <i class="bi bi-pencil"></i>
                    </button>
                    <button class="btn btn-outline-danger btn-sm" data-del="${r.id}" title="Удалить">
                      <i class="bi bi-trash"></i>
                    </button>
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
            state.sPage = nextPage
            loadServiceTable()
          },
        })
      )

      wrap.querySelectorAll('[data-edit]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const item = items.find((x) => x.id === Number(btn.dataset.edit))
          if (!item) return
          UI.openFormModal({
            title: `Редактировать ТО #${item.id} (${vehicleLabel(item.vehicle_id)})`,
            fields: serviceFields(true),
            values: item,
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
    } catch (err) {
      wrap.innerHTML = UI.errorHtml(err.message)
    }
  }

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
          <button id="btn-add-fueling" class="btn btn-primary btn-sm">
            <i class="bi bi-plus-lg me-1"></i>Добавить заправку
          </button>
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

    document.getElementById('btn-add-fueling').addEventListener('click', () => {
      UI.openFormModal({
        title: 'Добавить заправку',
        fields: fuelingFields(false),
        size: 'modal-lg',
        submitLabel: 'Создать',
        onSubmit: async (payload) => {
          await Api.request('/api/fleet/fuelings', {
            method: 'POST',
            body: JSON.stringify(payload),
          })
          UI.toast('Заправка добавлена')
          loadFuelingsTable()
        },
      })
    })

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
                <th class="text-end">Действия</th>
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
                  <td class="text-end text-nowrap">
                    <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${r.id}" title="Редактировать">
                      <i class="bi bi-pencil"></i>
                    </button>
                    <button class="btn btn-outline-danger btn-sm" data-del="${r.id}" title="Удалить">
                      <i class="bi bi-trash"></i>
                    </button>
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
            state.fPage = nextPage
            loadFuelingsTable()
          },
        })
      )

      wrap.querySelectorAll('[data-edit]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const item = items.find((x) => x.id === Number(btn.dataset.edit))
          if (!item) return
          UI.openFormModal({
            title: `Редактировать заправку #${item.id} (${vehicleLabel(item.vehicle_id)})`,
            fields: fuelingFields(true),
            values: item,
            size: 'modal-lg',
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
    } catch (err) {
      wrap.innerHTML = UI.errorHtml(err.message)
    }
  }

  function renderActiveTab() {
    if (state.tab === 'service') {
      renderServiceTab()
    } else {
      renderFuelingsTab()
    }
  }

  try {
    await loadVehiclesList()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

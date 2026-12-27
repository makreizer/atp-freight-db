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

  content.innerHTML = `
    <ul class="nav nav-tabs mb-3" id="fleet-tabs">
      <li class="nav-item">
        <button class="nav-link active" data-tab="vehicles">
          <i class="bi bi-truck me-1"></i>Транспортные средства
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="models">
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
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (v) => `
                <tr>
                  <td class="text-secondary">${v.id}</td>
                  <td><span class="badge text-bg-light border text-dark font-monospace fs-6">${UI.escape(v.plate_number)}</span></td>
                  <td class="fw-medium">${UI.escape(v.model?.model_name || `Модель #${v.model_id}`)}</td>
                  <td class="text-end">${v.model ? `${UI.formatNumber(v.model.capacity_kg)} кг` : '—'}</td>
                  <td class="text-end">${v.model ? `${UI.formatNumber(v.model.base_fuel_consumption)} л/100км` : '—'}</td>
                  <td class="text-end fw-semibold">${UI.formatNumber(v.mileage)} км</td>
                  ${
                    canEdit
                      ? `<td class="text-end text-nowrap">
                           <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${v.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${v.id}" title="Удалить">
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
            state.vPage = nextPage
            loadVehiclesTable()
          },
        })
      )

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
    if (state.tab === 'vehicles') {
      renderVehiclesTab()
    } else {
      renderModelsTab()
    }
  }

  try {
    await refreshModelsCache()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

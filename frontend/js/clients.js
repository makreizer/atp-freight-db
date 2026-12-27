window.Pages = window.Pages || {}

window.Pages.clients = async function renderClientsPage() {
  const content = document.getElementById('page-content')
  const canEdit = ['admin', 'dispatcher'].includes(Api.getUser()?.role)

  const state = {
    tab: 'clients',
    cQuery: '',
    cPage: 1,
    rQuery: '',
    rMinDist: '',
    rMaxDist: '',
    rPage: 1,
    tQuery: '',
    tPage: 1,
    pageSize: 15,
  }

  content.innerHTML = `
    <ul class="nav nav-tabs mb-3" id="logistics-ref-tabs">
      <li class="nav-item">
        <button class="nav-link active" data-tab="clients">
          <i class="bi bi-building me-1"></i>Клиенты
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="routes">
          <i class="bi bi-map me-1"></i>Маршруты
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="tariffs">
          <i class="bi bi-tags me-1"></i>Тарифы
        </button>
      </li>
    </ul>
    <div id="logistics-ref-body"></div>
  `

  content.querySelectorAll('#logistics-ref-tabs .nav-link').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.tab = btn.dataset.tab
      content.querySelectorAll('#logistics-ref-tabs .nav-link').forEach((b) =>
        b.classList.toggle('active', b === btn)
      )
      renderActiveTab()
    })
  })

  function clientFields() {
    return [
      {
        name: 'name',
        label: 'Наименование организации',
        type: 'text',
        required: true,
        placeholder: 'ООО «БелСтройЛогистик»',
      },
      {
        name: 'contact_person',
        label: 'Контактное лицо',
        type: 'text',
        required: true,
        col: 'col-md-6',
        placeholder: 'Иванов Иван Иванович',
      },
      {
        name: 'phone',
        label: 'Телефон',
        type: 'text',
        required: true,
        col: 'col-md-6',
        placeholder: '+79101234567',
      },
    ]
  }

  function routeFields() {
    return [
      {
        name: 'name',
        label: 'Название маршрута',
        type: 'text',
        required: true,
        col: 'col-md-8',
        placeholder: 'Белгород — Воронеж',
      },
      {
        name: 'total_distance_km',
        label: 'Протяжённость (км)',
        type: 'number',
        required: true,
        min: 0.1,
        step: '0.01',
        col: 'col-md-4',
      },
      {
        name: 'points_text',
        label: 'Пункты маршрута (каждый с новой строки или через запятую)',
        type: 'textarea',
        rows: 4,
        placeholder: 'Белгород\nСтарый Оскол\nВоронеж',
      },
    ]
  }

  function parseRoutePoints(text) {
    if (!text) return []
    const names = text
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    for (const name of names) {
      if (name.length < 2) {
        throw new Error(`Слишком короткое название пункта: «${name}» (минимум 2 символа)`)
      }
    }
    return names.map((point_name, idx) => ({
      order_number: idx + 1,
      point_name,
    }))
  }

  function tariffFields() {
    return [
      {
        name: 'name',
        label: 'Название тарифа',
        type: 'text',
        required: true,
        placeholder: 'Межгород Стандарт',
      },
      {
        name: 'price_per_km',
        label: 'Цена за 1 км (руб.)',
        type: 'number',
        required: true,
        min: 0,
        step: '0.01',
        col: 'col-md-6',
      },
      {
        name: 'price_per_kg',
        label: 'Цена за 1 кг (руб.)',
        type: 'number',
        required: true,
        min: 0,
        step: '0.01',
        col: 'col-md-6',
      },
    ]
  }

  // --- Клиенты ---
  function renderClientsTab() {
    const body = document.getElementById('logistics-ref-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="c-filter-form" class="d-flex align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 260px"
              id="c-search-q"
              placeholder="Поиск по названию, ФИО, телефону..."
              value="${UI.escape(state.cQuery)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-client" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить клиента
                 </button>`
              : ''
          }
        </div>
        <div id="c-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('c-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.cQuery = document.getElementById('c-search-q').value.trim()
      state.cPage = 1
      loadClientsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-client').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить клиента',
          fields: clientFields(),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/clients', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Клиент добавлен')
            loadClientsTable()
          },
        })
      })
    }

    loadClientsTable()
  }

  async function loadClientsTable() {
    const wrap = document.getElementById('c-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.cQuery,
        page: state.cPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/clients${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Клиенты не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Организация</th>
                <th>Контактное лицо</th>
                <th>Телефон</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (c) => `
                <tr>
                  <td class="text-secondary">${c.id}</td>
                  <td class="fw-medium">${UI.escape(c.name)}</td>
                  <td>${UI.escape(c.contact_person)}</td>
                  <td class="font-monospace small text-nowrap">${UI.escape(c.phone)}</td>
                  ${
                    canEdit
                      ? `<td class="text-end text-nowrap">
                           <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${c.id}" title="Редактировать">
                             <i class="bi bi-pencil"></i>
                           </button>
                           <button class="btn btn-outline-danger btn-sm" data-del="${c.id}" title="Удалить">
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
            state.cPage = nextPage
            loadClientsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать клиента #${item.id}`,
              fields: clientFields(),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/clients/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Данные клиента обновлены')
                loadClientsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить клиента «${item.name}»?`)) return
            try {
              await Api.request(`/api/clients/${item.id}`, { method: 'DELETE' })
              UI.toast('Клиент удалён', 'warning')
              loadClientsTable()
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

  // --- Маршруты ---
  function renderRoutesTab() {
    const body = document.getElementById('logistics-ref-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="r-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 220px"
              id="r-search-q"
              placeholder="Название маршрута..."
              value="${UI.escape(state.rQuery)}"
            />
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 120px"
              id="r-min-dist"
              min="0"
              placeholder="От (км)"
              value="${UI.escape(state.rMinDist)}"
            />
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 120px"
              id="r-max-dist"
              min="0"
              placeholder="До (км)"
              value="${UI.escape(state.rMaxDist)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-route" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить маршрут
                 </button>`
              : ''
          }
        </div>
        <div id="r-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('r-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.rQuery = document.getElementById('r-search-q').value.trim()
      state.rMinDist = document.getElementById('r-min-dist').value.trim()
      state.rMaxDist = document.getElementById('r-max-dist').value.trim()
      state.rPage = 1
      loadRoutesTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-route').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить маршрут',
          fields: routeFields(),
          submitLabel: 'Создать',
          onSubmit: async (raw) => {
            const payload = {
              name: raw.name,
              total_distance_km: raw.total_distance_km,
              points: parseRoutePoints(raw.points_text),
            }
            await Api.request('/api/routes', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Маршрут добавлен')
            loadRoutesTable()
          },
        })
      })
    }

    loadRoutesTable()
  }

  async function loadRoutesTable() {
    const wrap = document.getElementById('r-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.rQuery,
        min_distance: state.rMinDist,
        max_distance: state.rMaxDist,
        page: state.rPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/routes${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Маршруты не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Название</th>
                <th>Пункты следования</th>
                <th class="text-end">Дистанция</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map((r) => {
                  const pts = [...(r.points || [])]
                    .sort((a, b) => a.order_number - b.order_number)
                    .map((p) => `<span class="badge text-bg-light border text-dark">${UI.escape(p.point_name)}</span>`)
                    .join(' <i class="bi bi-arrow-right text-secondary small"></i> ')
                  return `
                    <tr>
                      <td class="text-secondary">${r.id}</td>
                      <td class="fw-medium text-nowrap">${UI.escape(r.name)}</td>
                      <td>${pts || '<span class="text-secondary small">Не указаны</span>'}</td>
                      <td class="text-end fw-semibold text-nowrap">${UI.formatNumber(r.total_distance_km)} км</td>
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
            state.rPage = nextPage
            loadRoutesTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            const pointsText = [...(item.points || [])]
              .sort((a, b) => a.order_number - b.order_number)
              .map((p) => p.point_name)
              .join('\n')
            UI.openFormModal({
              title: `Редактировать маршрут #${item.id}`,
              fields: routeFields(),
              values: { ...item, points_text: pointsText },
              onSubmit: async (raw) => {
                const payload = {
                  name: raw.name,
                  total_distance_km: raw.total_distance_km,
                  points: parseRoutePoints(raw.points_text),
                }
                await Api.request(`/api/routes/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Маршрут обновлён')
                loadRoutesTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить маршрут «${item.name}»?`)) return
            try {
              await Api.request(`/api/routes/${item.id}`, { method: 'DELETE' })
              UI.toast('Маршрут удалён', 'warning')
              loadRoutesTable()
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

  // --- Тарифы ---
  function renderTariffsTab() {
    const body = document.getElementById('logistics-ref-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="t-filter-form" class="d-flex align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 240px"
              id="t-search-q"
              placeholder="Поиск по названию тарифа..."
              value="${UI.escape(state.tQuery)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-tariff" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить тариф
                 </button>`
              : ''
          }
        </div>
        <div id="t-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('t-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.tQuery = document.getElementById('t-search-q').value.trim()
      state.tPage = 1
      loadTariffsTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-tariff').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить тариф',
          fields: tariffFields(),
          submitLabel: 'Создать',
          onSubmit: async (payload) => {
            await Api.request('/api/tariffs', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Тариф добавлен')
            loadTariffsTable()
          },
        })
      })
    }

    loadTariffsTable()
  }

  async function loadTariffsTable() {
    const wrap = document.getElementById('t-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.tQuery,
        page: state.tPage,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/tariffs${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Тарифы не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>Название тарифа</th>
                <th class="text-end">Ставка за 1 км</th>
                <th class="text-end">Ставка за 1 кг</th>
                ${canEdit ? '<th class="text-end">Действия</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (t) => `
                <tr>
                  <td class="text-secondary">${t.id}</td>
                  <td class="fw-medium">${UI.escape(t.name)}</td>
                  <td class="text-end fw-semibold">${UI.formatMoney(t.price_per_km)}</td>
                  <td class="text-end fw-semibold">${UI.formatMoney(t.price_per_kg)}</td>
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
            state.tPage = nextPage
            loadTariffsTable()
          },
        })
      )

      if (canEdit) {
        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать тариф «${item.name}»`,
              fields: tariffFields(),
              values: item,
              onSubmit: async (payload) => {
                await Api.request(`/api/tariffs/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Тариф обновлён')
                loadTariffsTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить тариф «${item.name}»?`)) return
            try {
              await Api.request(`/api/tariffs/${item.id}`, { method: 'DELETE' })
              UI.toast('Тариф удалён', 'warning')
              loadTariffsTable()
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
    if (state.tab === 'clients') renderClientsTab()
    else if (state.tab === 'routes') renderRoutesTab()
    else renderTariffsTab()
  }

  renderActiveTab()
}

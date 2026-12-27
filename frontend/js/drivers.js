window.Pages = window.Pages || {}

window.Pages.drivers = async function renderDriversPage() {
  const content = document.getElementById('page-content')
  const canEdit = ['admin', 'dispatcher'].includes(Api.getUser()?.role)

  const state = {
    tab: 'drivers',
    categories: [],
    q: '',
    categoryId: '',
    minExp: '',
    maxExp: '',
    page: 1,
    pageSize: 15,
  }

  function renderMainShell() {
    document.getElementById('page-title').textContent = 'Водители'
    content.innerHTML = `
      <ul class="nav nav-tabs mb-3" id="drivers-tabs">
        <li class="nav-item">
          <button class="nav-link ${state.tab === 'drivers' ? 'active' : ''}" data-tab="drivers">
            <i class="bi bi-person-vcard me-1"></i>Водители
          </button>
        </li>
        <li class="nav-item">
          <button class="nav-link ${state.tab === 'categories' ? 'active' : ''}" data-tab="categories">
            <i class="bi bi-card-checklist me-1"></i>Категории ВУ
          </button>
        </li>
      </ul>
      <div id="drivers-tab-body"></div>
    `

    content.querySelectorAll('#drivers-tabs .nav-link').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.tab = btn.dataset.tab
        content.querySelectorAll('#drivers-tabs .nav-link').forEach((b) =>
          b.classList.toggle('active', b === btn)
        )
        renderActiveTab()
      })
    })
  }

  async function refreshCategories() {
    const res = await Api.request('/api/license-categories')
    state.categories = Array.isArray(res) ? res : []
  }

  function formatYears(years) {
    const n = Number(years || 0)
    const mod10 = n % 10
    const mod100 = n % 100
    if (mod10 === 1 && mod100 !== 11) return `${n} год`
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} года`
    return `${n} лет`
  }

  function openAssignCategoryModal(driver, onDone) {
    const existingIds = new Set((driver.categories || []).map((c) => c.category_id))
    const available = state.categories.filter((c) => !existingIds.has(c.id))
    if (available.length === 0) {
      UI.toast('У водителя уже открыты все доступные категории ВУ', 'info')
      return
    }

    UI.openFormModal({
      title: `Добавить категорию ВУ — ${driver.full_name}`,
      submitLabel: 'Назначить',
      fields: [
        {
          name: 'category_id',
          label: 'Категория ВУ',
          type: 'select',
          valueType: 'number',
          required: true,
          col: 'col-md-6',
          options: available.map((c) => ({ value: c.id, label: c.category_name })),
        },
        {
          name: 'issue_date',
          label: 'Дата выдачи',
          type: 'date',
          required: true,
          col: 'col-md-6',
          defaultValue: UI.todayInput(),
        },
      ],
      onSubmit: async (payload) => {
        await Api.request(`/api/drivers/${driver.id}/categories`, {
          method: 'POST',
          body: JSON.stringify(payload),
        })
        UI.toast('Категория ВУ назначена')
        onDone()
      },
    })
  }

  // =========================================================================
  // КАРТОЧКА ВОДИТЕЛЯ (категории ВУ и вся история рейсов)
  // =========================================================================
  async function openDriverCard(driverId) {
    content.innerHTML = UI.loadingHtml('Загрузка карточки водителя...')
    try {
      const [driverRes, tripsRes, vehiclesRes, routesRes, tariffsRes] = await Promise.allSettled([
        Api.request(`/api/drivers/${driverId}`),
        Api.request(`/api/trips?driver_id=${driverId}&page=1&page_size=100`),
        Api.request('/api/fleet/vehicles?page=1&page_size=100'),
        Api.request('/api/routes?page=1&page_size=100'),
        Api.request('/api/tariffs?page=1&page_size=100'),
      ])

      if (driverRes.status !== 'fulfilled') {
        throw new Error(driverRes.reason?.message || 'Не удалось загрузить данные водителя')
      }

      const driver = driverRes.value
      const trips = tripsRes.status === 'fulfilled' ? tripsRes.value.items || [] : []
      const vehiclesMap = new Map(
        (vehiclesRes.status === 'fulfilled' ? vehiclesRes.value.items || [] : []).map((v) => [
          v.id,
          `${v.plate_number}${v.model ? ` (${v.model.model_name})` : ''}`,
        ])
      )
      const routesMap = new Map(
        (routesRes.status === 'fulfilled' ? routesRes.value.items || [] : []).map((r) => [r.id, r])
      )
      const tariffsMap = new Map(
        (tariffsRes.status === 'fulfilled' ? tariffsRes.value.items || [] : []).map((t) => [t.id, t.name])
      )

      const completed = trips.filter((t) => t.arrival_time !== null && t.arrival_time !== undefined)
      const active = trips.filter((t) => !t.arrival_time)
      const totalRevenue = completed.reduce((s, t) => s + Number(t.total_cost || 0), 0)
      const totalDist = completed.reduce((s, t) => {
        const route = routesMap.get(t.route_id)
        return s + Number(route?.total_distance_km || 0)
      }, 0)
      const avgCost = completed.length > 0 ? totalRevenue / completed.length : 0

      document.getElementById('page-title').textContent = `Карточка водителя — ${driver.full_name}`

      const catsHtml = (driver.categories || [])
        .map(
          (c) => `
            <span class="badge text-bg-light border text-dark d-inline-flex align-items-center gap-1 px-2 py-1">
              <strong>${UI.escape(c.category_name)}</strong>
              <span class="text-secondary">с ${UI.formatDate(c.issue_date)}</span>
              ${
                canEdit
                  ? `<button type="button" class="btn btn-link text-danger p-0 ms-1 lh-1" data-rm-cat="${c.category_id}" title="Удалить категорию">
                       <i class="bi bi-x-circle"></i>
                     </button>`
                  : ''
              }
            </span>
          `
        )
        .join('')

      content.innerHTML = `
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <div class="d-flex flex-wrap align-items-center gap-2">
            <button id="btn-back-drivers" class="btn btn-outline-secondary btn-sm">
              <i class="bi bi-arrow-left me-1"></i>К списку водителей
            </button>
            <span class="fw-bold fs-5">${UI.escape(driver.full_name)}</span>
            <span class="badge text-bg-primary">Стаж: ${formatYears(driver.experience_years)}</span>
            ${active.length > 0 ? '<span class="badge text-bg-warning">Сейчас в рейсе</span>' : ''}
          </div>
          ${
            canEdit
              ? `<div class="d-flex gap-2">
                   <button id="btn-dcard-add-cat" class="btn btn-outline-primary btn-sm">
                     <i class="bi bi-plus-circle me-1"></i>Добавить категорию
                   </button>
                   <button id="btn-dcard-edit" class="btn btn-outline-secondary btn-sm">
                     <i class="bi bi-pencil me-1"></i>Изменить
                   </button>
                 </div>`
              : ''
          }
        </div>

        <div class="panel-card py-2 px-3 mb-3 d-flex flex-wrap align-items-center gap-2">
          <span class="small text-secondary me-1"><i class="bi bi-card-checklist me-1"></i>Открытые категории ВУ:</span>
          ${catsHtml || '<span class="small text-secondary">Категории не назначены</span>'}
        </div>

        <div class="row g-3 mb-4">
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Выполнено рейсов</div>
              <div class="kpi-value">${completed.length}</div>
              <div class="small text-secondary mt-1">${active.length > 0 ? `В пути: ${active.length}` : 'Все рейсы закрыты'}</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Суммарная дистанция</div>
              <div class="kpi-value">${UI.formatNumber(totalDist)} км</div>
              <div class="small text-secondary mt-1">По маршрутам выполненных рейсов</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Выручка (выполненные)</div>
              <div class="kpi-value text-primary">${UI.formatMoney(totalRevenue)}</div>
              <div class="small text-secondary mt-1">Средний чек: ${UI.formatMoney(avgCost)}</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Стаж и категории</div>
              <div class="kpi-value">${formatYears(driver.experience_years)}</div>
              <div class="small text-secondary mt-1">Открыто категорий: ${(driver.categories || []).length}</div>
            </div>
          </div>
        </div>

        <div class="panel-card">
          <h3 class="h6 fw-bold mb-3">История рейсов водителя (${trips.length})</h3>
          ${
            trips.length === 0
              ? '<div class="text-secondary text-center py-4">Рейсы не найдены</div>'
              : `<div class="table-responsive">
                   <table class="table table-hover align-middle mb-0">
                     <thead>
                       <tr>
                         <th>ID</th>
                         <th>Транспорт</th>
                         <th>Маршрут / Тариф</th>
                         <th>Отправление → Прибытие</th>
                         <th class="text-end">Дистанция</th>
                         <th class="text-end">Стоимость</th>
                       </tr>
                     </thead>
                     <tbody>
                       ${trips
                         .map((t) => {
                           const route = routesMap.get(t.route_id)
                           const isActive = !t.arrival_time
                           return `
                             <tr>
                               <td class="text-secondary">#${t.id}</td>
                               <td class="fw-medium text-nowrap">${UI.escape(vehiclesMap.get(t.vehicle_id) || `ТС #${t.vehicle_id}`)}</td>
                               <td>
                                 <div class="small fw-medium">${UI.escape(route ? route.name : `Маршрут #${t.route_id}`)}</div>
                                 <div class="text-secondary" style="font-size: 12px">${UI.escape(tariffsMap.get(t.tariff_id) || `Тариф #${t.tariff_id}`)}</div>
                               </td>
                               <td class="small text-nowrap">
                                 <div>${UI.formatDateTime(t.departure_time)}</div>
                                 <div class="text-secondary">${t.arrival_time ? UI.formatDateTime(t.arrival_time) : '<span class="badge text-bg-warning">В пути</span>'}</div>
                               </td>
                               <td class="text-end text-nowrap">${route ? `${UI.formatNumber(route.total_distance_km)} км` : '—'}</td>
                               <td class="text-end text-nowrap">
                                 ${
                                   isActive
                                     ? `<span class="text-secondary">план ${UI.formatMoney(t.total_cost)}</span>`
                                     : `<span class="fw-semibold">${UI.formatMoney(t.total_cost)}</span>`
                                 }
                               </td>
                             </tr>
                           `
                         })
                         .join('')}
                     </tbody>
                   </table>
                 </div>`
          }
        </div>
      `

      document.getElementById('btn-back-drivers').addEventListener('click', () => {
        renderMainShell()
        renderActiveTab()
      })

      if (canEdit) {
        document.getElementById('btn-dcard-add-cat').addEventListener('click', () => {
          openAssignCategoryModal(driver, () => openDriverCard(driver.id))
        })

        document.getElementById('btn-dcard-edit').addEventListener('click', () => {
          UI.openFormModal({
            title: `Редактировать водителя #${driver.id}`,
            values: driver,
            fields: [
              { name: 'full_name', label: 'ФИО водителя', type: 'text', required: true },
              { name: 'experience_years', label: 'Стаж (лет)', type: 'number', required: true, min: 0, max: 70, col: 'col-md-6' },
            ],
            onSubmit: async (payload) => {
              await Api.request(`/api/drivers/${driver.id}`, {
                method: 'PATCH',
                body: JSON.stringify(payload),
              })
              UI.toast('Данные водителя обновлены')
              openDriverCard(driver.id)
            },
          })
        })

        content.querySelectorAll('[data-rm-cat]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const catId = Number(btn.dataset.rmCat)
            if (!confirm('Удалить эту категорию у водителя?')) return
            try {
              await Api.request(`/api/drivers/${driver.id}/categories/${catId}`, { method: 'DELETE' })
              UI.toast('Категория удалена', 'warning')
              openDriverCard(driver.id)
            } catch (err) {
              UI.toast(err.message, 'danger')
            }
          })
        })
      }
    } catch (err) {
      content.innerHTML = `
        <div class="mb-3">
          <button id="btn-back-drivers-err" class="btn btn-outline-secondary btn-sm">
            <i class="bi bi-arrow-left me-1"></i>К списку водителей
          </button>
        </div>
        ${UI.errorHtml(err.message)}
      `
      document.getElementById('btn-back-drivers-err').addEventListener('click', () => {
        renderMainShell()
        renderActiveTab()
      })
    }
  }

  // =========================================================================
  // ВКЛАДКА 1: СПИСОК ВОДИТЕЛЕЙ
  // =========================================================================
  function renderDriversTab() {
    const body = document.getElementById('drivers-tab-body')
    body.innerHTML = `
      <div class="panel-card">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
          <form id="d-filter-form" class="d-flex flex-wrap align-items-center gap-2">
            <input
              type="text"
              class="form-control form-control-sm"
              style="width: 220px"
              id="d-search-q"
              placeholder="Поиск по ФИО..."
              value="${UI.escape(state.q)}"
            />
            <select class="form-select form-select-sm" style="width: 165px" id="d-filter-cat">
              <option value="">Все категории</option>
              ${state.categories
                .map(
                  (c) =>
                    `<option value="${c.id}" ${String(c.id) === String(state.categoryId) ? 'selected' : ''}>Категория ${UI.escape(c.category_name)}</option>`
                )
                .join('')}
            </select>
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 115px"
              id="d-min-exp"
              min="0"
              max="70"
              placeholder="Стаж от"
              value="${UI.escape(state.minExp)}"
            />
            <input
              type="number"
              class="form-control form-control-sm"
              style="width: 115px"
              id="d-max-exp"
              min="0"
              max="70"
              placeholder="Стаж до"
              value="${UI.escape(state.maxExp)}"
            />
            <button type="submit" class="btn btn-outline-primary btn-sm">
              <i class="bi bi-search me-1"></i>Найти
            </button>
          </form>
          ${
            canEdit
              ? `<button id="btn-add-driver" class="btn btn-primary btn-sm">
                   <i class="bi bi-plus-lg me-1"></i>Добавить водителя
                 </button>`
              : ''
          }
        </div>
        <div id="d-table-wrap">${UI.loadingHtml()}</div>
      </div>
    `

    document.getElementById('d-filter-form').addEventListener('submit', (e) => {
      e.preventDefault()
      state.q = document.getElementById('d-search-q').value.trim()
      state.categoryId = document.getElementById('d-filter-cat').value
      state.minExp = document.getElementById('d-min-exp').value.trim()
      state.maxExp = document.getElementById('d-max-exp').value.trim()
      state.page = 1
      loadDriversTable()
    })

    if (canEdit) {
      document.getElementById('btn-add-driver').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Добавить водителя',
          submitLabel: 'Создать',
          fields: [
            { name: 'full_name', label: 'ФИО водителя', type: 'text', required: true, placeholder: 'Сидоров Пётр Иванович' },
            { name: 'experience_years', label: 'Стаж (лет)', type: 'number', required: true, min: 0, max: 70, defaultValue: 3, col: 'col-md-4' },
            {
              name: 'init_category_id',
              label: 'Основная категория ВУ',
              type: 'select',
              valueType: 'number',
              col: 'col-md-4',
              options: state.categories.map((c) => ({ value: c.id, label: c.category_name })),
            },
            {
              name: 'init_issue_date',
              label: 'Дата выдачи категории',
              type: 'date',
              col: 'col-md-4',
              defaultValue: UI.todayInput(),
            },
          ],
          onSubmit: async (raw) => {
            const categories = []
            if (raw.init_category_id) {
              if (!raw.init_issue_date) {
                throw new Error('Укажите дату выдачи выбранной категории ВУ')
              }
              categories.push({
                category_id: raw.init_category_id,
                issue_date: raw.init_issue_date,
              })
            }
            await Api.request('/api/drivers', {
              method: 'POST',
              body: JSON.stringify({
                full_name: raw.full_name,
                experience_years: raw.experience_years,
                categories,
              }),
            })
            UI.toast('Водитель добавлен')
            loadDriversTable()
          },
        })
      })
    }

    loadDriversTable()
  }

  async function loadDriversTable() {
    const wrap = document.getElementById('d-table-wrap')
    wrap.innerHTML = UI.loadingHtml()
    try {
      const qs = UI.buildQuery({
        q: state.q,
        category_id: state.categoryId,
        min_experience: state.minExp,
        max_experience: state.maxExp,
        page: state.page,
        page_size: state.pageSize,
      })
      const data = await Api.request(`/api/drivers${qs}`)
      const items = data.items || []

      if (items.length === 0) {
        wrap.innerHTML = `<div class="text-secondary text-center py-4">Водители не найдены</div>`
        return
      }

      wrap.innerHTML = `
        <div class="table-responsive">
          <table class="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th>ID</th>
                <th>ФИО</th>
                <th class="text-end">Стаж</th>
                <th>Категории ВУ</th>
                <th class="text-end">Действия</th>
              </tr>
            </thead>
            <tbody>
              ${items
                .map((d) => {
                  const badges = (d.categories || [])
                    .map(
                      (c) => `
                        <span
                          class="badge text-bg-light border text-dark me-1"
                          title="Выдана: ${UI.formatDate(c.issue_date)}"
                        >
                          ${UI.escape(c.category_name)}
                          <span class="text-secondary fw-normal" style="font-size: 11px">${UI.formatDate(c.issue_date)}</span>
                        </span>
                      `
                    )
                    .join('')
                  return `
                    <tr>
                      <td class="text-secondary">${d.id}</td>
                      <td>
                        <button type="button" class="btn btn-link p-0 fw-medium text-decoration-none text-start" data-open-card="${d.id}">
                          ${UI.escape(d.full_name)}
                        </button>
                      </td>
                      <td class="text-end text-nowrap">${formatYears(d.experience_years)}</td>
                      <td>${badges || '<span class="text-secondary small">Нет категорий</span>'}</td>
                      <td class="text-end text-nowrap">
                        <button class="btn btn-outline-primary btn-sm me-1" data-open-card="${d.id}" title="Карточка водителя">
                          <i class="bi bi-eye me-1"></i>Карточка
                        </button>
                        ${
                          canEdit
                            ? `<button class="btn btn-outline-success btn-sm me-1" data-add-cat="${d.id}" title="Назначить категорию ВУ">
                                 <i class="bi bi-plus-circle"></i>
                               </button>
                               <button class="btn btn-outline-secondary btn-sm me-1" data-edit="${d.id}" title="Редактировать">
                                 <i class="bi bi-pencil"></i>
                               </button>
                               <button class="btn btn-outline-danger btn-sm" data-del="${d.id}" title="Удалить">
                                 <i class="bi bi-trash"></i>
                               </button>`
                            : ''
                        }
                      </td>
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
            state.page = nextPage
            loadDriversTable()
          },
        })
      )

      wrap.querySelectorAll('[data-open-card]').forEach((btn) => {
        btn.addEventListener('click', () => openDriverCard(Number(btn.dataset.openCard)))
      })

      if (canEdit) {
        wrap.querySelectorAll('[data-add-cat]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.addCat))
            if (item) openAssignCategoryModal(item, loadDriversTable)
          })
        })

        wrap.querySelectorAll('[data-edit]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const item = items.find((x) => x.id === Number(btn.dataset.edit))
            if (!item) return
            UI.openFormModal({
              title: `Редактировать водителя #${item.id}`,
              values: item,
              fields: [
                { name: 'full_name', label: 'ФИО водителя', type: 'text', required: true },
                { name: 'experience_years', label: 'Стаж (лет)', type: 'number', required: true, min: 0, max: 70, col: 'col-md-6' },
              ],
              onSubmit: async (payload) => {
                await Api.request(`/api/drivers/${item.id}`, {
                  method: 'PATCH',
                  body: JSON.stringify(payload),
                })
                UI.toast('Данные водителя обновлены')
                loadDriversTable()
              },
            })
          })
        })

        wrap.querySelectorAll('[data-del]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const item = items.find((x) => x.id === Number(btn.dataset.del))
            if (!item || !confirm(`Удалить водителя «${item.full_name}»?`)) return
            try {
              await Api.request(`/api/drivers/${item.id}`, { method: 'DELETE' })
              UI.toast('Водитель удалён', 'warning')
              loadDriversTable()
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
  // ВКЛАДКА 2: СПРАВОЧНИК КАТЕГОРИЙ ВУ
  // =========================================================================
  async function renderCategoriesTab() {
    const body = document.getElementById('drivers-tab-body')
    body.innerHTML = UI.loadingHtml()
    try {
      await refreshCategories()
      body.innerHTML = `
        <div class="panel-card">
          <div class="d-flex align-items-center justify-content-between mb-3">
            <h3 class="h6 fw-bold mb-0">Справочник категорий водительского удостоверения</h3>
            ${
              canEdit
                ? `<button id="btn-add-license-cat" class="btn btn-primary btn-sm">
                     <i class="bi bi-plus-lg me-1"></i>Добавить категорию
                   </button>`
                : ''
            }
          </div>
          ${
            state.categories.length === 0
              ? '<div class="text-secondary text-center py-4">Категории не заведены</div>'
              : `<div class="table-responsive">
                   <table class="table table-hover align-middle mb-0" style="max-width: 520px">
                     <thead>
                       <tr>
                         <th>ID</th>
                         <th>Код категории</th>
                         ${canEdit ? '<th class="text-end">Действия</th>' : ''}
                       </tr>
                     </thead>
                     <tbody>
                       ${state.categories
                         .map(
                           (c) => `
                         <tr>
                           <td class="text-secondary">${c.id}</td>
                           <td><span class="badge text-bg-dark font-monospace fs-6">${UI.escape(c.category_name)}</span></td>
                           ${
                             canEdit
                               ? `<td class="text-end">
                                    <button class="btn btn-outline-danger btn-sm" data-del-cat="${c.id}" title="Удалить">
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
                 </div>`
          }
        </div>
      `

      if (canEdit) {
        document.getElementById('btn-add-license-cat').addEventListener('click', () => {
          UI.openFormModal({
            title: 'Добавить категорию ВУ',
            submitLabel: 'Создать',
            fields: [
              { name: 'category_name', label: 'Код категории (например, D, DE)', type: 'text', required: true, placeholder: 'D' },
            ],
            onSubmit: async (payload) => {
              await Api.request('/api/license-categories', {
                method: 'POST',
                body: JSON.stringify(payload),
              })
              UI.toast('Категория добавлена')
              renderCategoriesTab()
            },
          })
        })

        body.querySelectorAll('[data-del-cat]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const cat = state.categories.find((x) => x.id === Number(btn.dataset.delCat))
            if (!cat || !confirm(`Удалить категорию «${cat.category_name}»?`)) return
            try {
              await Api.request(`/api/license-categories/${cat.id}`, { method: 'DELETE' })
              UI.toast('Категория удалена', 'warning')
              renderCategoriesTab()
            } catch (err) {
              UI.toast(err.message, 'danger')
            }
          })
        })
      }
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  function renderActiveTab() {
    if (state.tab === 'drivers') renderDriversTab()
    else renderCategoriesTab()
  }

  try {
    await refreshCategories()
    renderMainShell()
    renderActiveTab()
  } catch (err) {
    content.innerHTML = UI.errorHtml(err.message)
  }
}

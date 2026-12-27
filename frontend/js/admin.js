window.Pages = window.Pages || {}

window.Pages.admin = async function renderAdminPage() {
  const content = document.getElementById('page-content')
  const currentUser = Api.getUser()

  const TABLE_LABELS = {
    users: 'Пользователи системы (users)',
    clients: 'Клиенты (clients)',
    vehicle_models: 'Модели ТС (vehicle_models)',
    vehicles: 'Транспортные средства (vehicles)',
    drivers: 'Водители (drivers)',
    routes: 'Маршруты (routes)',
    tariffs: 'Тарифы (tariffs)',
    transport_requests: 'Заявки на перевозку (transport_requests)',
    cargos: 'Грузы (cargos)',
    trips: 'Рейсы (trips)',
    waybills: 'Путевые листы (waybills)',
    fuelings: 'Заправки (fuelings)',
    maintenance: 'Техобслуживание и ремонты (maintenance)',
  }

  const ROLE_BADGES = {
    admin: '<span class="badge text-bg-danger">Администратор</span>',
    dispatcher: '<span class="badge text-bg-primary">Диспетчер</span>',
    mechanic: '<span class="badge text-bg-warning">Механик</span>',
  }

  const state = {
    tab: 'overview',
  }

  function formatBytes(bytes) {
    const num = Number(bytes || 0)
    if (num < 1024) return `${num} Б`
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} КБ`
    return `${(num / (1024 * 1024)).toFixed(2)} МБ`
  }

  content.innerHTML = `
    <ul class="nav nav-tabs mb-3" id="admin-tabs">
      <li class="nav-item">
        <button class="nav-link active" data-tab="overview">
          <i class="bi bi-database-gear me-1"></i>Состояние БД и кэш
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="backups">
          <i class="bi bi-hdd-stack me-1"></i>Резервные копии
        </button>
      </li>
      <li class="nav-item">
        <button class="nav-link" data-tab="users">
          <i class="bi bi-people me-1"></i>Пользователи
        </button>
      </li>
    </ul>
    <div id="admin-tab-body"></div>
  `

  content.querySelectorAll('#admin-tabs .nav-link').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.tab = btn.dataset.tab
      content.querySelectorAll('#admin-tabs .nav-link').forEach((b) =>
        b.classList.toggle('active', b === btn)
      )
      renderActiveTab()
    })
  })

  function openChangePasswordModal() {
    UI.openFormModal({
      title: 'Сменить пароль текущего пользователя',
      submitLabel: 'Обновить пароль',
      fields: [
        { name: 'current_password', label: 'Текущий пароль', type: 'password', required: true },
        { name: 'new_password', label: 'Новый пароль (минимум 8 символов)', type: 'password', required: true },
      ],
      onSubmit: async (payload) => {
        if ((payload.new_password || '').length < 8) {
          throw new Error('Новый пароль должен содержать минимум 8 символов')
        }
        await Api.request('/api/auth/change-password', {
          method: 'POST',
          body: JSON.stringify(payload),
        })
        UI.toast('Пароль успешно обновлён')
      },
    })
  }

  async function triggerBackup(onDone) {
    try {
      UI.toast('Создание резервной копии pg_dump...', 'info')
      const res = await Api.request('/api/admin/backups', { method: 'POST' })
      UI.toast(
        `Бэкап создан: ${res.filename} (${formatBytes(res.size_bytes)}, объектов: ${res.toc_entries})`,
        'success'
      )
      if (onDone) onDone()
    } catch (err) {
      UI.toast(err.message, 'danger')
    }
  }

  async function flushCache() {
    try {
      const res = await Api.request('/api/admin/cache', { method: 'DELETE' })
      UI.toast(res.detail || 'Кэш отчётов Redis очищен')
    } catch (err) {
      UI.toast(err.message, 'danger')
    }
  }

  // =========================================================================
  // ВКЛАДКА 1: СТАТИСТИКА БД И ОБСЛУЖИВАНИЕ
  // =========================================================================
  async function renderOverviewTab() {
    const body = document.getElementById('admin-tab-body')
    body.innerHTML = UI.loadingHtml('Загрузка статистики системы...')

    try {
      const stats = await Api.request('/api/admin/stats')
      const tableEntries = Object.entries(stats.table_counts || {})
      const totalRows = tableEntries.reduce((s, [, cnt]) => s + Number(cnt || 0), 0)
      const redisOk = stats.redis_status === 'connected'

      body.innerHTML = `
        <div class="row g-3 mb-4">
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Размер базы PostgreSQL</div>
              <div class="kpi-value text-primary">${UI.escape(stats.database_size_pretty)}</div>
              <div class="small text-secondary mt-1">${UI.formatNumber(stats.database_size_bytes)} байт</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Всего записей в БД</div>
              <div class="kpi-value">${UI.formatNumber(totalRows)}</div>
              <div class="small text-secondary mt-1">В ${tableEntries.length} основных таблицах</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Кэш Redis</div>
              <div class="kpi-value">
                <span class="badge ${redisOk ? 'text-bg-success' : 'text-bg-warning'} fs-6">
                  ${redisOk ? 'Подключён' : UI.escape(stats.redis_status)}
                </span>
              </div>
              <div class="small text-secondary mt-1">Кэширование аналитических отчётов</div>
            </div>
          </div>
          <div class="col-md-3">
            <div class="kpi-card">
              <div class="kpi-label">Резервных копий</div>
              <div class="kpi-value">${stats.backups_count}</div>
              <div class="small text-secondary mt-1">Архивы pg_dump (.dump + SHA-256)</div>
            </div>
          </div>
        </div>

        <div class="panel-card mb-4">
          <h3 class="h6 fw-bold mb-3">Быстрые операции обслуживания</h3>
          <div class="d-flex flex-wrap gap-2">
            <button id="btn-admin-backup-now" class="btn btn-primary btn-sm">
              <i class="bi bi-cloud-arrow-down me-1"></i>Создать резервную копию сейчас
            </button>
            <button id="btn-admin-flush-cache" class="btn btn-outline-warning btn-sm">
              <i class="bi bi-lightning-charge me-1"></i>Очистить кэш отчётов Redis
            </button>
            <button id="btn-admin-change-pwd" class="btn btn-outline-secondary btn-sm">
              <i class="bi bi-key me-1"></i>Сменить мой пароль
            </button>
          </div>
        </div>

        <div class="panel-card">
          <h3 class="h6 fw-bold mb-3">Наполнение таблиц базы данных</h3>
          <div class="table-responsive">
            <table class="table table-hover align-middle mb-0">
              <thead>
                <tr>
                  <th>Таблица</th>
                  <th class="text-end">Количество записей</th>
                </tr>
              </thead>
              <tbody>
                ${tableEntries
                  .map(
                    ([key, val]) => `
                  <tr>
                    <td class="fw-medium">${UI.escape(TABLE_LABELS[key] || key)}</td>
                    <td class="text-end fw-semibold">${UI.formatNumber(val)}</td>
                  </tr>
                `
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
        </div>
      `

      document.getElementById('btn-admin-backup-now').addEventListener('click', () => triggerBackup(renderOverviewTab))
      document.getElementById('btn-admin-flush-cache').addEventListener('click', flushCache)
      document.getElementById('btn-admin-change-pwd').addEventListener('click', openChangePasswordModal)
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  // =========================================================================
  // ВКЛАДКА 2: РЕЗЕРВНЫЕ КОПИИ
  // =========================================================================
  async function renderBackupsTab() {
    const body = document.getElementById('admin-tab-body')
    body.innerHTML = UI.loadingHtml('Загрузка списка резервных копий...')

    try {
      const backups = await Api.request('/api/admin/backups')
      const items = Array.isArray(backups) ? backups : []

      body.innerHTML = `
        <div class="panel-card">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
            <div>
              <h3 class="h6 fw-bold mb-0">Архивы резервных копий PostgreSQL</h3>
              <div class="small text-secondary">Формат custom (-F c -Z 6) с проверкой pg_restore --list и ротацией</div>
            </div>
            <button id="btn-create-backup" class="btn btn-primary btn-sm">
              <i class="bi bi-plus-lg me-1"></i>Создать бэкап
            </button>
          </div>
          ${
            items.length === 0
              ? '<div class="text-secondary text-center py-4">Резервные копии ещё не создавались</div>'
              : `<div class="table-responsive">
                   <table class="table table-hover align-middle mb-0">
                     <thead>
                       <tr>
                         <th>Файл дампа</th>
                         <th>Дата создания</th>
                         <th class="text-end">Размер</th>
                         <th>Контрольная сумма SHA-256</th>
                       </tr>
                     </thead>
                     <tbody>
                       ${items
                         .map(
                           (b) => `
                         <tr>
                           <td class="font-monospace fw-semibold">${UI.escape(b.filename)}</td>
                           <td class="text-nowrap">${UI.formatDateTime(b.created_at)}</td>
                           <td class="text-end text-nowrap">${formatBytes(b.size_bytes)}</td>
                           <td class="font-monospace small text-secondary" title="${UI.escape(b.sha256 || '')}">
                             ${b.sha256 ? `${UI.escape(b.sha256.slice(0, 24))}…` : '—'}
                           </td>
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

      document.getElementById('btn-create-backup').addEventListener('click', () => triggerBackup(renderBackupsTab))
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  // =========================================================================
  // ВКЛАДКА 3: ПОЛЬЗОВАТЕЛИ СИСТЕМЫ
  // =========================================================================
  async function renderUsersTab() {
    const body = document.getElementById('admin-tab-body')
    body.innerHTML = UI.loadingHtml('Загрузка списка пользователей...')

    try {
      const users = await Api.request('/api/auth/users')
      const items = Array.isArray(users) ? users : []

      body.innerHTML = `
        <div class="panel-card">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
            <h3 class="h6 fw-bold mb-0">Учётные записи и роли доступа (RBAC)</h3>
            <button id="btn-add-user" class="btn btn-primary btn-sm">
              <i class="bi bi-person-plus me-1"></i>Добавить пользователя
            </button>
          </div>
          <div class="table-responsive">
            <table class="table table-hover align-middle mb-0">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Логин</th>
                  <th>ФИО</th>
                  <th>Роль</th>
                  <th>Статус</th>
                  <th>Создан</th>
                  <th class="text-end">Управление</th>
                </tr>
              </thead>
              <tbody>
                ${items
                  .map((u) => {
                    const isSelf = currentUser && u.id === currentUser.id
                    return `
                      <tr>
                        <td class="text-secondary">${u.id}</td>
                        <td class="font-monospace fw-semibold">${UI.escape(u.username)}</td>
                        <td class="fw-medium">${UI.escape(u.full_name)}</td>
                        <td>${ROLE_BADGES[u.role] || UI.escape(u.role)}</td>
                        <td>
                          ${
                            u.is_active
                              ? '<span class="badge text-bg-success">Активен</span>'
                              : '<span class="badge text-bg-secondary">Заблокирован</span>'
                          }
                        </td>
                        <td class="small text-nowrap text-secondary">${UI.formatDateTime(u.created_at)}</td>
                        <td class="text-end text-nowrap">
                          ${
                            isSelf
                              ? '<span class="small text-secondary">Текущий пользователь</span>'
                              : `<button
                                   class="btn btn-sm ${u.is_active ? 'btn-outline-danger' : 'btn-outline-success'}"
                                   data-toggle-user="${u.id}"
                                   data-next-active="${!u.is_active}"
                                 >
                                   <i class="bi ${u.is_active ? 'bi-lock' : 'bi-unlock'} me-1"></i>${u.is_active ? 'Заблокировать' : 'Активировать'}
                                 </button>`
                          }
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

      document.getElementById('btn-add-user').addEventListener('click', () => {
        UI.openFormModal({
          title: 'Создать пользователя',
          submitLabel: 'Создать',
          fields: [
            { name: 'username', label: 'Логин (3–64 символа)', type: 'text', required: true, col: 'col-md-6', placeholder: 'dispatcher2' },
            {
              name: 'role',
              label: 'Роль',
              type: 'select',
              required: true,
              col: 'col-md-6',
              defaultValue: 'dispatcher',
              options: [
                { value: 'admin', label: 'Администратор' },
                { value: 'dispatcher', label: 'Диспетчер' },
                { value: 'mechanic', label: 'Механик' },
              ],
            },
            { name: 'full_name', label: 'ФИО сотрудника', type: 'text', required: true, placeholder: 'Смирнов Олег Викторович' },
            { name: 'password', label: 'Пароль (минимум 8 символов)', type: 'password', required: true },
          ],
          onSubmit: async (payload) => {
            if ((payload.password || '').length < 8) {
              throw new Error('Пароль должен содержать минимум 8 символов')
            }
            await Api.request('/api/auth/users', {
              method: 'POST',
              body: JSON.stringify(payload),
            })
            UI.toast('Пользователь создан')
            renderUsersTab()
          },
        })
      })

      body.querySelectorAll('[data-toggle-user]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const userId = Number(btn.dataset.toggleUser)
          const nextActive = btn.dataset.nextActive === 'true'
          const actionText = nextActive ? 'активировать' : 'заблокировать'
          if (!confirm(`Вы уверены, что хотите ${actionText} пользователя #${userId}?`)) return
          try {
            await Api.request(`/api/auth/users/${userId}/status`, {
              method: 'PATCH',
              body: JSON.stringify({ is_active: nextActive }),
            })
            UI.toast(nextActive ? 'Пользователь активирован' : 'Пользователь заблокирован', nextActive ? 'success' : 'warning')
            renderUsersTab()
          } catch (err) {
            UI.toast(err.message, 'danger')
          }
        })
      })
    } catch (err) {
      body.innerHTML = UI.errorHtml(err.message)
    }
  }

  function renderActiveTab() {
    if (state.tab === 'overview') renderOverviewTab()
    else if (state.tab === 'backups') renderBackupsTab()
    else renderUsersTab()
  }

  renderActiveTab()
}

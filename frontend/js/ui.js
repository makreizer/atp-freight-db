const UI = {
  moneyFmt: new Intl.NumberFormat('ru-RU', {
    style: 'currency',
    currency: 'RUB',
    maximumFractionDigits: 2,
  }),

  numFmt: new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }),

  escape(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
  },

  formatMoney(value) {
    if (value === null || value === undefined || value === '') return '—'
    return this.moneyFmt.format(Number(value))
  },

  formatNumber(value) {
    if (value === null || value === undefined || value === '') return '—'
    return this.numFmt.format(Number(value))
  },

  formatDate(value) {
    if (!value) return '—'
    const d = new Date(value)
    if (Number.isNaN(d.getTime())) return this.escape(value)
    return d.toLocaleDateString('ru-RU')
  },

  formatDateTime(value) {
    if (!value) return '—'
    const d = new Date(value)
    if (Number.isNaN(d.getTime())) return this.escape(value)
    return d.toLocaleString('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  },

  todayInput() {
    const now = new Date()
    const pad = (n) => String(n).padStart(2, '0')
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  },

  nowDateTimeInput() {
    const now = new Date()
    const pad = (n) => String(n).padStart(2, '0')
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`
  },

  buildQuery(params = {}) {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([key, val]) => {
      if (val !== null && val !== undefined && String(val).trim() !== '') {
        qs.set(key, String(val).trim())
      }
    })
    const str = qs.toString()
    return str ? `?${str}` : ''
  },

  loadingHtml(text = 'Загрузка данных...') {
    return `
      <div class="d-flex align-items-center gap-2 text-secondary py-4">
        <div class="spinner-border spinner-border-sm"></div>
        <span>${this.escape(text)}</span>
      </div>
    `
  },

  errorHtml(message) {
    return `<div class="alert alert-danger mb-0">${this.escape(message)}</div>`
  },

  toast(message, variant = 'success') {
    const container = document.getElementById('toast-container')
    if (!container) return

    const el = document.createElement('div')
    el.className = `toast align-items-center text-bg-${variant} border-0`
    el.role = 'alert'
    el.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${this.escape(message)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>
    `
    container.appendChild(el)
    const toast = new bootstrap.Toast(el, { delay: 3500 })
    el.addEventListener('hidden.bs.toast', () => el.remove())
    toast.show()
  },

  renderFields(fields, values = {}) {
    return fields
      .map((f) => {
        const rawVal = values[f.name] ?? f.defaultValue ?? ''
        const id = `modal-field-${f.name}`
        const req = f.required ? 'required' : ''
        const reqMark = f.required ? ' <span class="text-danger">*</span>' : ''
        const colClass = f.col || 'col-12'

        if (f.type === 'checkbox') {
          const checked = Boolean(rawVal) ? 'checked' : ''
          return `
            <div class="${colClass}">
              <div class="form-check mt-2">
                <input class="form-check-input" type="checkbox" id="${id}" name="${f.name}" ${checked} />
                <label class="form-check-label small fw-semibold" for="${id}">${this.escape(f.label)}</label>
              </div>
            </div>
          `
        }

        if (f.type === 'select') {
          const placeholderOpt = f.required
            ? `<option value="" disabled ${rawVal === '' ? 'selected' : ''}>Выберите...</option>`
            : `<option value="">— Не выбрано —</option>`
          const opts = (f.options || [])
            .map((opt) => {
              const selected = String(opt.value) === String(rawVal) ? 'selected' : ''
              return `<option value="${this.escape(opt.value)}" ${selected}>${this.escape(opt.label)}</option>`
            })
            .join('')
          return `
            <div class="${colClass}">
              <label class="form-label small fw-semibold mb-1" for="${id}">${this.escape(f.label)}${reqMark}</label>
              <select class="form-select form-select-sm" id="${id}" name="${f.name}" ${req}>
                ${placeholderOpt}${opts}
              </select>
            </div>
          `
        }

        if (f.type === 'textarea') {
          return `
            <div class="${colClass}">
              <label class="form-label small fw-semibold mb-1" for="${id}">${this.escape(f.label)}${reqMark}</label>
              <textarea class="form-control form-control-sm" id="${id}" name="${f.name}" rows="${f.rows || 2}" placeholder="${this.escape(f.placeholder || '')}" ${req}>${this.escape(rawVal)}</textarea>
            </div>
          `
        }

        const step = f.step ? `step="${f.step}"` : ''
        const min = f.min !== undefined ? `min="${f.min}"` : ''
        const max = f.max !== undefined ? `max="${f.max}"` : ''
        let inputVal = rawVal
        if (f.type === 'date' && typeof rawVal === 'string' && rawVal.length > 10) {
          inputVal = rawVal.slice(0, 10)
        }
        if (f.type === 'datetime-local' && typeof rawVal === 'string' && rawVal.length >= 16) {
          inputVal = rawVal.slice(0, 16)
        }

        return `
          <div class="${colClass}">
            <label class="form-label small fw-semibold mb-1" for="${id}">${this.escape(f.label)}${reqMark}</label>
            <input
              type="${f.type || 'text'}"
              class="form-control form-control-sm"
              id="${id}"
              name="${f.name}"
              value="${this.escape(inputVal)}"
              placeholder="${this.escape(f.placeholder || '')}"
              ${step} ${min} ${max} ${req}
            />
          </div>
        `
      })
      .join('')
  },

  readForm(form, fields) {
    const payload = {}
    for (const f of fields) {
      const el = form.elements.namedItem(f.name)
      if (!el) continue

      if (f.type === 'checkbox') {
        payload[f.name] = el.checked
        continue
      }

      const raw = el.value.trim()
      if (raw === '') {
        if (!f.omitIfEmpty) {
          payload[f.name] = null
        }
        continue
      }

      if (f.type === 'number' || f.valueType === 'number') {
        payload[f.name] = Number(raw)
      } else {
        payload[f.name] = raw
      }
    }
    return payload
  },

  openFormModal({ title, fields, values = {}, submitLabel = 'Сохранить', size = '', onSubmit }) {
    const modalEl = document.getElementById('app-modal')
    const dialogEl = modalEl.querySelector('.modal-dialog')
    dialogEl.className = `modal-dialog modal-dialog-centered ${size}`

    modalEl.querySelector('.modal-content').innerHTML = `
      <form id="app-modal-form">
        <div class="modal-header">
          <h5 class="modal-title h6 fw-bold">${this.escape(title)}</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <div id="app-modal-error" class="alert alert-danger py-2 small d-none"></div>
          <div class="row g-3">
            ${this.renderFields(fields, values)}
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-light btn-sm" data-bs-dismiss="modal">Отмена</button>
          <button type="submit" id="app-modal-submit" class="btn btn-primary btn-sm fw-semibold">${this.escape(submitLabel)}</button>
        </div>
      </form>
    `

    const modal = bootstrap.Modal.getOrCreateInstance(modalEl)
    const form = document.getElementById('app-modal-form')
    const errBox = document.getElementById('app-modal-error')
    const submitBtn = document.getElementById('app-modal-submit')

    form.addEventListener('submit', async (e) => {
      e.preventDefault()
      errBox.classList.add('d-none')
      submitBtn.disabled = true
      try {
        const payload = this.readForm(form, fields)
        await onSubmit(payload)
        modal.hide()
      } catch (err) {
        errBox.textContent = err.message || 'Ошибка сохранения'
        errBox.classList.remove('d-none')
      } finally {
        submitBtn.disabled = false
      }
    })

    modal.show()
  },

  renderPagination({ total, page, pageSize, onChange }) {
    const pages = Math.max(1, Math.ceil(total / pageSize))
    const wrap = document.createElement('div')
    wrap.className = 'd-flex flex-wrap align-items-center justify-content-between gap-2 mt-3'
    wrap.innerHTML = `
      <div class="small text-secondary">Всего записей: <strong>${total}</strong> (стр. ${page} из ${pages})</div>
      <div class="btn-group btn-group-sm">
        <button class="btn btn-outline-secondary" data-dir="prev" ${page <= 1 ? 'disabled' : ''}>
          <i class="bi bi-chevron-left"></i> Назад
        </button>
        <button class="btn btn-outline-secondary" data-dir="next" ${page >= pages ? 'disabled' : ''}>
          Вперёд <i class="bi bi-chevron-right"></i>
        </button>
      </div>
    `
    wrap.querySelector('[data-dir="prev"]').addEventListener('click', () => {
      if (page > 1) onChange(page - 1)
    })
    wrap.querySelector('[data-dir="next"]').addEventListener('click', () => {
      if (page < pages) onChange(page + 1)
    })
    return wrap
  },
}

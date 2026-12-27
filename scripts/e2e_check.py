import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
SCREENSHOTS_DIR = Path("screenshots")
SCREENSHOTS_DIR.mkdir(exist_ok=True)

USERS = {
    "admin": ("admin", "Admin1234!"),
    "dispatcher": ("dispatcher", "Dispatcher1234!"),
    "mechanic": ("mechanic", "Mechanic1234!"),
}

issues: list[str] = []


def ok(msg: str) -> None:
    print(f"  [OK]   {msg}")


def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")
    issues.append(msg)


def api_req(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def wait_settled(page) -> None:
    page.wait_for_load_state("networkidle")
    try:
        page.locator("#page-content .spinner-border").first.wait_for(state="detached", timeout=10000)
    except Exception:
        pass
    page.wait_for_timeout(250)


def check_page_health(page, label: str, net_errors: list[str], js_errors: list[str]) -> None:
    if js_errors:
        fail(f"{label}: JS-ошибки -> {'; '.join(js_errors)}")
        js_errors.clear()

    if net_errors:
        fail(f"{label}: ошибки сети -> {'; '.join(net_errors)}")
        net_errors.clear()

    danger_alerts = page.locator("#page-content .alert-danger:visible")
    if danger_alerts.count() > 0:
        text = danger_alerts.first.inner_text().strip()
        fail(f"{label}: красная ошибка на экране -> {text}")

    body_text = page.locator("#page-content").inner_text()
    if "находится в разработке" in body_text.lower():
        fail(f"{label}: осталась заглушка «в разработке»")


def login_ui(page, username: str, password: str) -> None:
    page.goto(BASE_URL, wait_until="networkidle")
    if page.locator("#app-view:not(.d-none)").count() > 0:
        page.locator("#logout-btn").click()
        page.locator("#login-view:not(.d-none)").wait_for(timeout=10000)

    page.fill("#login-username", username)
    page.fill("#login-password", password)
    page.click("#login-submit")
    page.locator("#app-view:not(.d-none)").wait_for(timeout=10000)
    wait_settled(page)


def logout_ui(page) -> None:
    page.click("#logout-btn")
    page.locator("#login-view:not(.d-none)").wait_for(timeout=10000)


def launch_browser(pw):
    for channel in ("msedge", "chrome", None):
        try:
            kwargs = {"headless": True}
            if channel:
                kwargs["channel"] = channel
            browser = pw.chromium.launch(**kwargs)
            print(f"Браузер запущен: {channel or 'chromium'}")
            return browser
        except Exception:
            continue
    raise RuntimeError(
        "Не удалось запустить браузер. Выполни: playwright install chromium"
    )


def run_api_checks() -> dict[str, str]:
    print("\n=== 1. Проверка API, ролей (RBAC), Redis-кэша, CSV/PDF и бэкапа ===")
    st, raw = api_req("GET", "/health")
    if st == 200:
        ok(f"/health -> {raw.decode('utf-8')}")
    else:
        fail(f"/health вернул {st}")

    st, _ = api_req("POST", "/api/auth/login", body={"username": "admin", "password": "wrong_password123"})
    if st == 401:
        ok("Неверный пароль корректно отклонён (401)")
    else:
        fail(f"Неверный пароль вернул {st} вместо 401")

    tokens: dict[str, str] = {}
    for role, (user, pwd) in USERS.items():
        st, raw = api_req("POST", "/api/auth/login", body={"username": user, "password": pwd})
        if st == 200:
            tokens[role] = json.loads(raw)["access_token"]
            ok(f"Логин {role} успешен")
        else:
            fail(f"Логин {role} упал: {st}")

    rbac_matrix = [
        ("GET", "/api/admin/stats", "admin", 200, None),
        ("GET", "/api/admin/stats", "dispatcher", 403, None),
        ("GET", "/api/admin/stats", "mechanic", 403, None),
        ("GET", "/api/clients", "dispatcher", 200, None),
        ("GET", "/api/clients", "mechanic", 403, None),
        ("GET", "/api/requests", "mechanic", 403, None),
        ("GET", "/api/reports/client-revenue", "dispatcher", 200, None),
        ("GET", "/api/reports/client-revenue", "mechanic", 403, None),
        ("GET", "/api/reports/maintenance-control", "mechanic", 200, None),
        ("GET", "/api/reports/fuel-analysis", "mechanic", 200, None),
        ("POST", "/api/fleet/maintenance", "dispatcher", 403, {"vehicle_id": 1, "service_date": "2026-12-27", "mileage_at_service": 1, "description": "x", "cost": 1}),
        ("POST", "/api/drivers", "dispatcher", 403, {"full_name": "Тест", "experience_years": 1, "categories": []}),
        ("POST", "/api/drivers", "mechanic", 403, {"full_name": "Тест", "experience_years": 1, "categories": []}),
    ]
    rbac_bad = 0
    for method, path, role, expected, body in rbac_matrix:
        if role not in tokens:
            continue
        st, _ = api_req(method, path, tokens[role], body)
        if st != expected:
            fail(f"RBAC {role} {method} {path}: получили {st}, ожидали {expected}")
            rbac_bad += 1
    if rbac_bad == 0:
        ok(f"Матрица RBAC: {len(rbac_matrix)}/{len(rbac_matrix)} пройдено")

    # Redis кэш + экспорт CSV/PDF
    if "admin" in tokens:
        api_req("DELETE", "/api/admin/cache", tokens["admin"])
        rep_bad = 0
        for slug in ("client-revenue", "fleet-utilization", "fuel-analysis", "maintenance-control", "driver-performance"):
            st1, r1 = api_req("GET", f"/api/reports/{slug}", tokens["admin"])
            st2, r2 = api_req("GET", f"/api/reports/{slug}", tokens["admin"])
            if st1 != 200 or st2 != 200:
                fail(f"Отчёт {slug}: статусы {st1}/{st2}")
                rep_bad += 1
                continue
            c1, c2 = json.loads(r1).get("cached"), json.loads(r2).get("cached")
            if not (c1 is False and c2 is True):
                fail(f"Redis-кэш на {slug}: ожидали False->True, получили {c1}->{c2}")
                rep_bad += 1
            for fmt in ("csv", "pdf"):
                stf, rf = api_req("GET", f"/api/reports/{slug}/export?format={fmt}", tokens["admin"])
                if stf != 200 or len(rf) < 100:
                    fail(f"Экспорт {slug}.{fmt}: статус {stf}, байт={len(rf)}")
                    rep_bad += 1
        if rep_bad == 0:
            ok("Все 5 отчётов, Redis (miss -> hit) и экспорт CSV/PDF работают")

        st, raw = api_req("POST", "/api/admin/backups", tokens["admin"])
        if st == 201:
            info = json.loads(raw)
            ok(f"Бэкап pg_dump создан: {info['filename']} ({info['size_bytes']} байт, объектов: {info['toc_entries']})")
        else:
            fail(f"Бэкап pg_dump упал: {st} {raw.decode('utf-8', 'ignore')}")

    return tokens


def run_ui_crawl(page, net_errors: list[str], js_errors: list[str]) -> None:
    print("\n=== 2. Полный обход интерфейса под всеми 3 ролями ===")
    for role, (user, pwd) in USERS.items():
        print(f"\n--- Роль: {role} ---")
        net_errors.clear()
        js_errors.clear()
        login_ui(page, user, pwd)
        check_page_health(page, f"{role}/dashboard", net_errors, js_errors)
        page.screenshot(path=str(SCREENSHOTS_DIR / f"{role}_dashboard.png"), full_page=True)

        nav_buttons = page.locator("#sidebar-nav .sidebar-link")
        sections = [nav_buttons.nth(idx).get_attribute("data-section") for idx in range(nav_buttons.count())]
        ok(f"Меню {role}: {', '.join(sections)}")

        for section in sections:
            if section == "dashboard":
                continue
            page.locator(f'#sidebar-nav .sidebar-link[data-section="{section}"]').click()
            wait_settled(page)
            check_page_health(page, f"{role}/{section}", net_errors, js_errors)

            if role == "admin":
                page.screenshot(path=str(SCREENSHOTS_DIR / f"admin_{section}.png"), full_page=True)

            # Прокликиваем все внутренние вкладки раздела (nav-tabs и nav-pills)
            tab_sel = "#page-content .nav-tabs .nav-link, #page-content .nav-pills .nav-link"
            tabs_count = page.locator(tab_sel).count()
            for tab_idx in range(tabs_count):
                tab_el = page.locator(tab_sel).nth(tab_idx)
                tab_name = tab_el.inner_text().strip()
                tab_el.click()
                wait_settled(page)
                check_page_health(page, f"{role}/{section}/{tab_name}", net_errors, js_errors)

            # Возвращаемся на 1-ю вкладку и проверяем карточку ТС / водителя
            if section in ("vehicles", "drivers") and tabs_count > 0:
                page.locator(tab_sel).first.click()
                wait_settled(page)
                card_btn = page.locator('#page-content button:has-text("Карточка")').first
                if card_btn.count() > 0:
                    card_btn.click()
                    wait_settled(page)
                    check_page_health(page, f"{role}/{section}/Карточка", net_errors, js_errors)
                    if role == "admin":
                        page.screenshot(path=str(SCREENSHOTS_DIR / f"admin_{section}_card.png"), full_page=True)
                    inner_tabs = page.locator("#page-content .nav-tabs .nav-link")
                    for inner_idx in range(inner_tabs.count()):
                        inner_name = inner_tabs.nth(inner_idx).inner_text().strip()
                        inner_tabs.nth(inner_idx).click()
                        wait_settled(page)
                        check_page_health(page, f"{role}/{section}/Карточка/{inner_name}", net_errors, js_errors)

            ok(f"Раздел {role}/{section} проверен")

        logout_ui(page)


def run_e2e_relay(page, admin_token: str, net_errors: list[str], js_errors: list[str]) -> None:
    print("\n=== 3. Сквозной сценарий: Диспетчер -> Механик -> Диспетчер (с автоочисткой) ===")
    created = {"request_id": None, "trip_id": None, "waybill_id": None, "fueling_id": None, "vehicle_id": None, "orig_mileage": None}

    try:
        # 1. Диспетчер создаёт заявку через UI и отправляет её в рейс
        login_ui(page, *USERS["dispatcher"])
        page.locator('#sidebar-nav .sidebar-link[data-section="trips"]').click()
        wait_settled(page)

        page.click("#btn-add-request")
        page.locator("#app-modal form").wait_for(timeout=5000)
        first_cid = page.locator('#app-modal select[name="client_id"] option:not([value=""])').first.get_attribute("value")
        page.select_option('#app-modal select[name="client_id"]', first_cid)
        page.fill('#app-modal input[name="cargo_desc"]', "AUTOTEST_CARGO_PLAYWRIGHT")
        page.fill('#app-modal input[name="cargo_weight"]', "3500")
        page.fill('#app-modal input[name="cargo_volume"]', "12")
        page.click('#app-modal button[type="submit"]')
        page.locator("#app-modal").wait_for(state="hidden", timeout=10000)
        wait_settled(page)

        # Находим ID созданной заявки
        st, raw = api_req("GET", "/api/requests?sort_by=id&sort_order=desc&page=1&page_size=20", admin_token)
        req_items = json.loads(raw)["items"]
        target_req = next((r for r in req_items if any(c["description"] == "AUTOTEST_CARGO_PLAYWRIGHT" for c in r["cargos"])), None)
        if not target_req:
            fail("Не найдена созданная через UI тестовая заявка")
            return
        created["request_id"] = target_req["id"]
        ok(f"Диспетчер создал заявку #{created['request_id']} через UI")

        # Отправляем заявку в рейс одной кнопкой
        page.locator(f'[data-dispatch="{created["request_id"]}"]').click()
        page.locator("#dispatch-wizard-form").wait_for(timeout=10000)
        chosen_veh_id = int(page.locator("#dw-vehicle").input_value())
        created["vehicle_id"] = chosen_veh_id
        _, veh_raw = api_req("GET", f"/api/fleet/vehicles/{chosen_veh_id}", admin_token)
        created["orig_mileage"] = json.loads(veh_raw)["mileage"]

        page.click("#dw-submit")
        page.locator("#app-modal").wait_for(state="hidden", timeout=10000)
        wait_settled(page)

        _, trip_raw = api_req("GET", f"/api/trips?request_id={created['request_id']}", admin_token)
        trips = json.loads(trip_raw)["items"]
        if not trips:
            fail("Мастер отправки не создал рейс")
            return
        created["trip_id"] = trips[0]["id"]
        _, wb_raw = api_req("GET", f"/api/waybills?trip_id={created['trip_id']}", admin_token)
        wbs = json.loads(wb_raw)["items"]
        if not wbs:
            fail("Мастер отправки не выписал путевой лист автоматически")
            return
        created["waybill_id"] = wbs[0]["id"]
        ok(f"Автоматически выпущен рейс #{created['trip_id']} и ПЛ {wbs[0]['waybill_number']}")
        logout_ui(page)

        # 2. Механик вносит заправку по активному рейсу (без ручного ввода ID)
        login_ui(page, *USERS["mechanic"])
        page.locator('#sidebar-nav .sidebar-link[data-section="maintenance"]').click()
        wait_settled(page)
        page.locator('#maint-tabs button[data-tab="fuelings"]').click()
        wait_settled(page)

        page.click("#btn-add-fueling")
        page.locator("#sf-fuel-form").wait_for(timeout=5000)
        page.select_option("#sf-trip", str(created["trip_id"]))
        page.fill("#sf-liters", "50")
        page.click("#sf-submit")
        page.locator("#app-modal").wait_for(state="hidden", timeout=10000)
        wait_settled(page)

        _, fuel_raw = api_req("GET", f"/api/fleet/fuelings?trip_id={created['trip_id']}", admin_token)
        fuels = json.loads(fuel_raw)["items"]
        if not fuels:
            fail("Механик не смог сохранить заправку по активному рейсу")
            return
        created["fueling_id"] = fuels[0]["id"]
        ok(f"Механик внёс заправку #{created['fueling_id']} (+50 л) по активному рейсу #{created['trip_id']}")
        logout_ui(page)

        # 3. Диспетчер закрывает рейс и видит +50 л от механика
        login_ui(page, *USERS["dispatcher"])
        page.locator('#sidebar-nav .sidebar-link[data-section="trips"]').click()
        wait_settled(page)
        page.locator('#ops-tabs button[data-tab="trips"]').click()
        wait_settled(page)
        page.check("#t-only-active")
        wait_settled(page)

        page.locator(f'[data-complete-trip="{created["trip_id"]}"]').click()
        page.locator("#complete-trip-form").wait_for(timeout=10000)
        modal_text = page.locator("#complete-trip-form").inner_text()
        if "+50" in modal_text:
            ok("В окне закрытия рейса автоматически подтянулись +50 л от механика")
        else:
            fail("В окне закрытия рейса не отобразилась заправка +50 л от механика")

        page.click("#ct-submit")
        page.locator("#app-modal").wait_for(state="hidden", timeout=10000)
        wait_settled(page)

        _, req_after = api_req("GET", f"/api/requests/{created['request_id']}", admin_token)
        req_status = json.loads(req_after)["status"]
        if req_status == "completed":
            ok(f"Рейс закрыт, заявка #{created['request_id']} автоматически перешла в completed")
        else:
            fail(f"После закрытия рейса статус заявки = {req_status}, ожидался completed")

        check_page_health(page, "e2e_relay", net_errors, js_errors)
        logout_ui(page)

    finally:
        # Автоочистка тестовых данных, чтобы БД осталась чистой
        if created["fueling_id"]:
            api_req("DELETE", f"/api/fleet/fuelings/{created['fueling_id']}", admin_token)
        if created["waybill_id"]:
            api_req("DELETE", f"/api/waybills/{created['waybill_id']}", admin_token)
        if created["trip_id"]:
            api_req("DELETE", f"/api/trips/{created['trip_id']}", admin_token)
        if created["request_id"]:
            api_req("DELETE", f"/api/requests/{created['request_id']}", admin_token)
        if created["vehicle_id"] and created["orig_mileage"] is not None:
            api_req("PATCH", f"/api/fleet/vehicles/{created['vehicle_id']}", admin_token, {"mileage": created["orig_mileage"]})
        print("  [CLEAN] Тестовые записи удалены, пробег ТС восстановлен.")


def main() -> None:
    tokens = run_api_checks()
    net_errors: list[str] = []
    js_errors: list[str] = []

    with sync_playwright() as pw:
        browser = launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("console", lambda msg: js_errors.append(msg.text) if msg.type == "error" else None)
        page.on(
            "response",
            lambda resp: net_errors.append(f"{resp.status} {resp.url}")
            if resp.status >= 400 and not resp.url.endswith("favicon.ico")
            else None,
        )

        run_ui_crawl(page, net_errors, js_errors)
        if "admin" in tokens:
            st_a, raw_a = api_req("POST", "/api/auth/login", body={"username": USERS["admin"][0], "password": USERS["admin"][1]})
            if st_a == 200:
                fresh_admin = json.loads(raw_a)["access_token"]
                st_old, raw_old = api_req("GET", "/api/requests?sort_by=id&sort_order=desc&page=1&page_size=20", fresh_admin)
                if st_old == 200:
                    for r in json.loads(raw_old).get("items", []):
                        if any(c.get("description") == "AUTOTEST_CARGO_PLAYWRIGHT" for c in r.get("cargos", [])):
                            api_req("DELETE", f"/api/requests/{r['id']}", fresh_admin)
                run_e2e_relay(page, fresh_admin, net_errors, js_errors)

        browser.close()

    print("\n" + "=" * 60)
    if not issues:
        print(f"ВСЁ ЧИСТО! Ошибок: 0. Скриншоты сохранены в {SCREENSHOTS_DIR.resolve()}")
    else:
        print(f"НАЙДЕНО ПРОБЛЕМ: {len(issues)}")
        for item in issues:
            print(f"  - {item}")
        sys.exit(1)


if __name__ == "__main__":
    main()




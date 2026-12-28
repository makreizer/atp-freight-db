import http.client
import json
import os
import statistics
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

HOST = os.getenv("BENCH_HOST", "127.0.0.1")
PORT = int(os.getenv("BENCH_PORT", "8000"))

REPORTS = [
    ("client-revenue", "Выручка по клиентам"),
    ("fleet-utilization", "Загрузка автопарка"),
    ("fuel-analysis", "Расход топлива"),
    ("maintenance-control", "Контроль ТО"),
    ("driver-performance", "Работа водителей"),
]


class KeepAliveClient:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.conn = http.client.HTTPConnection(host, port, timeout=30)

    def req(self, method, path, token=None, body=None):
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Connection": "keep-alive"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"

        t0 = time.perf_counter()
        try:
            self.conn.request(method, path, body=payload, headers=headers)
            resp = self.conn.getresponse()
            raw = resp.read()
        except http.client.HTTPException:
            self.conn.close()
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=30)
            t0 = time.perf_counter()
            self.conn.request(method, path, body=payload, headers=headers)
            resp = self.conn.getresponse()
            raw = resp.read()
        ms = (time.perf_counter() - t0) * 1000.0
        data = json.loads(raw) if raw else {}
        return resp.status, data, ms

    def close(self):
        self.conn.close()


def percentile(values, p):
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def main():
    client = KeepAliveClient(HOST, PORT)
    try:
        st, data, _ = client.req("POST", "/api/auth/login", body={"username": "admin", "password": "Admin1234!"})
        assert st == 200, f"Ошибка входа admin: {st} {data}"
        token = data["access_token"]

        # Прогрев пулов соединений БД и Redis
        client.req("GET", "/api/reports/client-revenue", token)

        print("=== 1. Проверка инвалидации кэша при изменении данных ===")
        client.req("DELETE", "/api/admin/cache", token)
        _, r1, ms1 = client.req("GET", "/api/reports/client-revenue", token)
        _, r2, ms2 = client.req("GET", "/api/reports/client-revenue", token)
        assert r1["cached"] is False and r2["cached"] is True
        print(f"  1) Первый запрос (PostgreSQL): cached={r1['cached']}, {ms1:.2f} мс")
        print(f"  2) Повторный запрос (Redis):   cached={r2['cached']}, {ms2:.2f} мс")

        test_client_id = None
        try:
            st_c, created, _ = client.req(
                "POST",
                "/api/clients",
                token,
                {"name": "ООО Тест Инвалидации Кэша", "contact_person": "Тестов И.И.", "phone": "+79990009876"},
            )
            assert st_c == 201, f"Не удалось создать клиента: {st_c} {created}"
            test_client_id = created["id"]
            _, r3, ms3 = client.req("GET", "/api/reports/client-revenue", token)
            assert r3["cached"] is False, "Кэш НЕ сбросился после POST /api/clients!"
            print(f"  3) После POST /api/clients:    cached={r3['cached']}, {ms3:.2f} мс [OK — кэш сброшен]")
        finally:
            if test_client_id is not None:
                client.req("DELETE", f"/api/clients/{test_client_id}", token)

        print("\n=== 2. Время отклика: PostgreSQL (cold) vs Redis (warm) ===")
        cold_means = {}
        warm_means = {}
        header = f"{'Отчёт':<26} | {'БД ср., мс':>10} | {'БД p95':>8} | {'Redis ср.':>9} | {'Redis p95':>9} | {'Ускорение':>9}"
        print(header)
        print("-" * len(header))

        for slug, title in REPORTS:
            cold_times = []
            for _ in range(15):
                client.req("DELETE", "/api/admin/cache", token)
                st_r, body_r, ms = client.req("GET", f"/api/reports/{slug}", token)
                assert st_r == 200 and body_r["cached"] is False
                cold_times.append(ms)

            warm_times = []
            for _ in range(40):
                st_r, body_r, ms = client.req("GET", f"/api/reports/{slug}", token)
                assert st_r == 200 and body_r["cached"] is True
                warm_times.append(ms)

            c_mean = statistics.mean(cold_times)
            c_p95 = percentile(cold_times, 95)
            w_mean = statistics.mean(warm_times)
            w_p95 = percentile(warm_times, 95)
            speedup = c_mean / w_mean if w_mean > 0 else 0.0
            cold_means[slug] = c_mean
            warm_means[slug] = w_mean
            print(f"{title:<26} | {c_mean:>10.2f} | {c_p95:>8.2f} | {w_mean:>9.2f} | {w_p95:>9.2f} | {speedup:>8.2f}x")

        avg_cold = statistics.mean(cold_means.values())
        avg_warm = statistics.mean(warm_means.values())
        print("-" * len(header))
        print(f"{'СРЕДНЕЕ ПО 5 ОТЧЁТАМ':<26} | {avg_cold:>10.2f} | {'—':>8} | {avg_warm:>9.2f} | {'—':>9} | {avg_cold / avg_warm:>8.2f}x")

        print("\n=== 3. Нагрузочный прогон (200 запросов + 3 инвалидации) ===")
        client.req("DELETE", "/api/admin/cache", token)
        query_pool = [
            "/api/reports/client-revenue?limit=10",
            "/api/reports/client-revenue?limit=25",
            "/api/reports/fleet-utilization",
            "/api/reports/fuel-analysis",
            "/api/reports/maintenance-control",
            "/api/reports/driver-performance?limit=25",
            "/api/reports/client-revenue?date_from=2026-10-01&date_to=2026-12-31&limit=25",
            "/api/reports/fuel-analysis?date_from=2026-10-01&date_to=2026-12-31",
        ]
        schedule = [query_pool[step % 5] if step % 10 < 7 else query_pool[5 + (step % 3)] for step in range(200)]

        hits = 0
        misses = 0
        load_times = []
        for idx, path in enumerate(schedule, start=1):
            if idx in {60, 120, 180}:
                client.req("DELETE", "/api/admin/cache", token)
            st_l, body_l, ms = client.req("GET", path, token)
            assert st_l == 200
            load_times.append(ms)
            if body_l["cached"]:
                hits += 1
            else:
                misses += 1

        total = hits + misses
        hit_rate = (hits / total) * 100.0
        print(f"  Всего запросов:       {total}")
        print(f"  Попаданий (HIT):      {hits}")
        print(f"  Промахов (MISS):      {misses}")
        print(f"  Доля попаданий:       {hit_rate:.1f}%")
        print(f"  Среднее время ответа: {statistics.mean(load_times):.2f} мс (медиана {statistics.median(load_times):.2f} мс, p95 {percentile(load_times, 95):.2f} мс)")
        print(f"  Экономия времени vs БД без кэша: ~{(1 - statistics.mean(load_times) / avg_cold) * 100:.1f}%")
    finally:
        client.close()


if __name__ == "__main__":
    main()

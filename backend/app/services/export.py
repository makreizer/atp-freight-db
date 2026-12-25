import csv
from datetime import date, datetime
from decimal import Decimal
import io
from pathlib import Path
from typing import Any, Optional, Sequence
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.reports import (
    ClientRevenueReport,
    DriverPerformanceReport,
    FleetUtilizationReport,
    FuelAnalysisReport,
    MaintenanceControlReport,
    ReportMeta,
)

FONT_REGULAR_NAME = "AtpCyrillic"
FONT_BOLD_NAME = "AtpCyrillicBold"

REGULAR_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/DejaVuSans.ttf"),
    Path("C:/Windows/Fonts/tahoma.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
)

BOLD_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("C:/Windows/Fonts/DejaVuSans-Bold.ttf"),
    Path("C:/Windows/Fonts/tahomabd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
)

MAINTENANCE_STATUS_LABELS = {
    "overdue": "Просрочено",
    "soon": "Скоро ТО",
    "no_records": "Нет записей",
    "ok": "В норме",
}


def register_cyrillic_fonts() -> tuple[str, str]:
    registered = set(pdfmetrics.getRegisteredFontNames())
    regular_font = "Helvetica"
    bold_font = "Helvetica-Bold"

    if FONT_REGULAR_NAME in registered:
        regular_font = FONT_REGULAR_NAME
    else:
        for path in REGULAR_FONT_CANDIDATES:
            if path.is_file():
                pdfmetrics.registerFont(TTFont(FONT_REGULAR_NAME, str(path)))
                regular_font = FONT_REGULAR_NAME
                break

    if FONT_BOLD_NAME in registered:
        bold_font = FONT_BOLD_NAME
    else:
        for path in BOLD_FONT_CANDIDATES:
            if path.is_file():
                pdfmetrics.registerFont(TTFont(FONT_BOLD_NAME, str(path)))
                bold_font = FONT_BOLD_NAME
                break
        else:
            bold_font = regular_font

    return regular_font, bold_font


def format_cell_value(value: Any, empty: str = "") -> str:
    if value is None:
        return empty
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return str(value)


def format_period_subtitle(report: ReportMeta) -> str:
    if report.date_from and report.date_to:
        period = f"Период: с {report.date_from:%d.%m.%Y} по {report.date_to:%d.%m.%Y}"
    elif report.date_from:
        period = f"Период: с {report.date_from:%d.%m.%Y}"
    elif report.date_to:
        period = f"Период: по {report.date_to:%d.%m.%Y}"
    else:
        period = "Период: за всё время"
    generated = report.generated_at.strftime("%d.%m.%Y %H:%M UTC")
    return f"{period} | Сформирован: {generated}"


def build_csv_bytes(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([format_cell_value(cell) for cell in row])
    return buffer.getvalue().encode("utf-8-sig")


def build_pdf_bytes(
    title: str,
    subtitle: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    col_weights: Optional[Sequence[float]] = None,
) -> bytes:
    regular_font, bold_font = register_cyrillic_fonts()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    title_style = ParagraphStyle(
        name="ReportTitle",
        fontName=bold_font,
        fontSize=14,
        leading=18,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        name="ReportSubtitle",
        fontName=regular_font,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    header_cell_style = ParagraphStyle(
        name="TableHeader",
        fontName=bold_font,
        fontSize=8,
        leading=10,
        textColor=colors.white,
    )
    body_cell_style = ParagraphStyle(
        name="TableBody",
        fontName=regular_font,
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#0F172A"),
    )

    table_data: list[list[Paragraph]] = [
        [Paragraph(escape(str(header)), header_cell_style) for header in headers]
    ]

    if rows:
        for row in rows:
            table_data.append(
                [
                    Paragraph(escape(format_cell_value(cell, empty="—")), body_cell_style)
                    for cell in row
                ]
            )
    else:
        empty_row = ["Нет данных за выбранный период"] + [""] * (len(headers) - 1)
        table_data.append(
            [Paragraph(escape(cell), body_cell_style) for cell in empty_row]
        )

    weights = list(col_weights) if col_weights else [1.0] * len(headers)
    total_weight = sum(weights) or 1.0
    col_widths = [doc.width * (weight / total_weight) for weight in weights]

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    story = [
        Paragraph(escape(title), title_style),
        Paragraph(escape(subtitle), subtitle_style),
        table,
        Spacer(1, 6),
    ]
    doc.build(story)
    return buffer.getvalue()


# ============================================================================
# Подготовка табличных данных для 5 аналитических отчётов
# ============================================================================


def client_revenue_table(
    report: ClientRevenueReport,
) -> tuple[str, list[str], list[list[Any]], list[float]]:
    title = "Отчёт по выручке и объёму перевозок по клиентам"
    headers = [
        "ID",
        "Клиент",
        "Заявок",
        "Рейсов",
        "Общий вес (кг)",
        "Выручка (руб.)",
    ]
    rows = [
        [
            item.client_id,
            item.client_name,
            item.requests_count,
            item.trips_count,
            item.total_weight_kg,
            item.total_revenue,
        ]
        for item in report.items
    ]
    weights = [0.7, 3.3, 1.0, 1.0, 1.5, 1.5]
    return title, headers, rows, weights


def fleet_utilization_table(
    report: FleetUtilizationReport,
) -> tuple[str, list[str], list[list[Any]], list[float]]:
    title = "Отчёт по загрузке автопарка и пробегу"
    headers = [
        "ID ТС",
        "Госномер",
        "Модель",
        "Рейсов",
        "Пробег по ПЛ (км)",
        "Выручка (руб.)",
        "Текущий пробег (км)",
    ]
    rows = [
        [
            item.vehicle_id,
            item.plate_number,
            item.model_name,
            item.trips_count,
            item.waybill_distance_km,
            item.total_revenue,
            item.current_mileage,
        ]
        for item in report.items
    ]
    weights = [0.7, 1.3, 2.0, 0.9, 1.4, 1.5, 1.4]
    return title, headers, rows, weights


def fuel_analysis_table(
    report: FuelAnalysisReport,
) -> tuple[str, list[str], list[list[Any]], list[float]]:
    title = "Отчёт по расходу топлива и отклонениям от нормы"
    headers = [
        "Госномер",
        "Модель",
        "Норма (л/100 км)",
        "Заправлено (л)",
        "Затраты (руб.)",
        "Пробег (км)",
        "Факт (л/100 км)",
        "Отклонение (л/100 км)",
    ]
    rows = [
        [
            item.plate_number,
            item.model_name,
            item.base_fuel_consumption,
            item.total_liters,
            item.total_fuel_cost,
            item.distance_km,
            item.actual_consumption_per_100km,
            item.deviation_per_100km,
        ]
        for item in report.items
    ]
    weights = [1.2, 1.8, 1.1, 1.1, 1.3, 1.0, 1.1, 1.2]
    return title, headers, rows, weights


def maintenance_control_table(
    report: MaintenanceControlReport,
) -> tuple[str, list[str], list[list[Any]], list[float]]:
    title = "Отчёт по контролю сроков и затрат на ТО"
    headers = [
        "Госномер",
        "Модель",
        "Пробег (км)",
        "Последнее ТО",
        "После ТО (км)",
        "После ТО (дн.)",
        "Интервал (км / дн.)",
        "Статус",
        "Работ ТО",
        "Затраты (руб.)",
    ]
    rows = [
        [
            item.plate_number,
            item.model_name,
            item.current_mileage,
            item.last_service_date,
            item.km_since_service,
            item.days_since_service,
            f"{item.service_interval_km} / {item.service_interval_days}",
            MAINTENANCE_STATUS_LABELS.get(item.maintenance_status, item.maintenance_status),
            item.records_count,
            item.total_maintenance_cost,
        ]
        for item in report.items
    ]
    weights = [1.1, 1.6, 1.0, 1.0, 1.0, 0.9, 1.2, 1.0, 0.8, 1.2]
    return title, headers, rows, weights


def driver_performance_table(
    report: DriverPerformanceReport,
) -> tuple[str, list[str], list[list[Any]], list[float]]:
    title = "Отчёт по эффективности работы водителей"
    headers = [
        "ID",
        "ФИО водителя",
        "Стаж (лет)",
        "Рейсов",
        "Суммарный путь (км)",
        "Выручка (руб.)",
        "Средний рейс (руб.)",
    ]
    rows = [
        [
            item.driver_id,
            item.full_name,
            item.experience_years,
            item.trips_count,
            item.total_distance_km,
            item.total_revenue,
            item.avg_trip_cost,
        ]
        for item in report.items
    ]
    weights = [0.6, 2.8, 0.9, 0.9, 1.4, 1.5, 1.5]
    return title, headers, rows, weights

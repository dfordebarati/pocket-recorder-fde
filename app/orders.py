"""Orders the analysis found, with the money worked out here in code: each line's total, the order total,
the advance and what is still due. The model only copies the numbers that were said, because it can
add up wrongly and a shop cannot bill from a guess."""

import sqlite3

COLUMNS = """o.id, o.recording_id, o.customer, o.advance, o.delivery_phrase, o.delivery_date, o.said_at_ms,
             s.id AS segment_id, r.title, r.device_id, r.recorded_at"""


def list_orders(conn: sqlite3.Connection, *, recording_id: str | None = None, customer: str | None = None) -> list[dict]:
    """Orders with their lines and totals, soonest delivery first."""
    rows = conn.execute(
        f"""SELECT {COLUMNS} FROM orders o JOIN recordings r ON r.id = o.recording_id
            LEFT JOIN segments s ON s.recording_id = o.recording_id AND s.start_ms = o.said_at_ms
            WHERE (? IS NULL OR o.recording_id = ?)
              AND (? IS NULL OR lower(coalesce(o.customer, '')) LIKE '%' || lower(?) || '%')
            ORDER BY o.delivery_date IS NULL, o.delivery_date, r.recorded_at_utc, o.id""",
        (recording_id, recording_id, customer, customer)).fetchall()
    found = [dict(row) for row in rows]
    lines: dict[int, list[dict]] = {order["id"]: [] for order in found}
    if lines:
        marks = ",".join("?" * len(lines))
        for line in conn.execute(f"SELECT order_id, item, quantity, unit, unit_price FROM order_lines "
                                 f"WHERE order_id IN ({marks}) ORDER BY id", list(lines)):
            lines[line["order_id"]].append(dict(line))
    return [priced(order, lines[order["id"]]) for order in found]


def priced(order: dict, lines: list[dict]) -> dict:
    """Adds line totals, the order total and the amount due. A total is given only when every line has
    both a quantity and a price; a partial sum would look like the whole bill."""
    lines = [{**line, "total": _times(line["quantity"], line["unit_price"]), "label": _label(line)} for line in lines]
    total = round(sum(line["total"] for line in lines), 2) \
        if lines and all(line["total"] is not None for line in lines) else None
    due = round(total - (order["advance"] or 0), 2) if total is not None else None
    return {**order, "lines": lines, "total": total, "due": due}


def _label(line: dict) -> str:
    """How a line reads: "20 metres blue cotton". The unit is left out when the item already says it,
    so a unit of "boxes" on "packaging boxes" reads "2000 packaging boxes", not "2000 boxes packaging boxes"."""
    unit = line["unit"]
    if unit and unit.strip().lower() in line["item"].lower().split():
        unit = None
    quantity = _number(line["quantity"]) if line["quantity"] is not None else None
    return " ".join(part for part in (quantity, unit, line["item"]) if part)


def summary(orders: list[dict]) -> dict:
    priced_orders = [order for order in orders if order["total"] is not None]
    return {
        "orders": len(orders),
        "value": round(sum(order["total"] for order in priced_orders), 2),
        "advance": round(sum(order["advance"] or 0 for order in orders), 2),
        "due": round(sum(order["due"] for order in priced_orders), 2),
        "unpriced": len(orders) - len(priced_orders),
    }


def describe(order: dict) -> str:
    """One line of plain text for the chat's tool results."""
    parts = []
    for line in order["lines"]:
        price = f" at {_number(line['unit_price'])} each" if line["unit_price"] is not None else ""
        total = f" = {_number(line['total'])}" if line["total"] is not None else ""
        parts.append(f"{line['label']}{price}{total}")
    money = [f"total {_number(order['total'])}" if order["total"] is not None else "total unknown (a price or quantity is missing)"]
    if order["advance"] is not None:
        money.append(f"advance {_number(order['advance'])}")
    if order["due"] is not None:
        money.append(f"still due {_number(order['due'])}")
    delivery = ""
    if order["delivery_phrase"] or order["delivery_date"]:
        delivery = f"; delivery {order['delivery_phrase'] or ''} {('(' + order['delivery_date'] + ')') if order['delivery_date'] else ''}".rstrip()
    return f"{order['customer'] or 'Customer not named'}: {'; '.join(parts)}; {', '.join(money)}{delivery}"


def _times(quantity: float | None, unit_price: float | None) -> float | None:
    return round(quantity * unit_price, 2) if quantity is not None and unit_price is not None else None


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")

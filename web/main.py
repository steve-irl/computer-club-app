from fastapi import FastAPI, Request, Form
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
import mysql.connector

app = FastAPI()
templates = Jinja2Templates(directory="templates")


def get_db():
    return mysql.connector.connect(
        host="db",
        user="club_user",
        password="userclub",
        database="computer_club"
    )


@app.get("/")
def index(request: Request):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            s.id, s.number, s.status, s.hall_id,
            h.name AS hall_name, h.price_coefficient,
            p.cpu, p.gpu, p.ram_gb,
            sess.id AS active_session_id,
            sess.start_time AS session_start,
            c.full_name AS active_client_name,
            c.deposit_balance AS active_client_balance,
            t.name AS active_tariff_name,
            t.price AS active_tariff_price,
            COALESCE((SELECT SUM(total_price) FROM orders WHERE session_id = sess.id), 0) AS bar_total
        FROM seats s
        JOIN halls h ON s.hall_id = h.id
        JOIN pc_specs p ON s.pc_id = p.id
        LEFT JOIN sessions sess ON s.id = sess.seat_id AND sess.status = 'active'
        LEFT JOIN clients c ON sess.client_id = c.id
        LEFT JOIN tariffs t ON sess.tariff_id = t.id
        ORDER BY s.number ASC
    """)
    seats = cursor.fetchall()

    for seat in seats:
        if seat["session_start"]:
            seat["session_start_str"] = seat["session_start"].strftime("%Y-%m-%d %H:%M:%S")
        else:
            seat["session_start_str"] = ""
        # Which hall has no free seats (analytic SQL, not computed in code)
    cursor.execute("""
        SELECT h.id,
               CASE WHEN COUNT(CASE WHEN s.status = 'available' THEN 1 END) = 0
                    THEN 1 ELSE 0 END AS is_full
        FROM halls h
        LEFT JOIN seats s ON s.hall_id = h.id
        GROUP BY h.id
    """)
    full_by_hall = {row["id"]: bool(row["is_full"]) for row in cursor.fetchall()}

    # Group seats into zones: VIP first, then the other halls by id
    zones_map = {}
    for seat in seats:
        zone = zones_map.setdefault(seat["hall_id"], {
            "id": seat["hall_id"],
            "name": seat["hall_name"],
            "coefficient": seat["price_coefficient"],
            "is_full": full_by_hall.get(seat["hall_id"], False),
            "seats": []
        })
        zone["seats"].append(seat)
    zones = sorted(zones_map.values(), key=lambda z: (0 if z["name"] == "VIP" else 1, z["id"]))

    cursor.execute("SELECT * FROM tariffs")
    tariffs = cursor.fetchall()

    cursor.execute("SELECT id, full_name, deposit_balance FROM clients")
    clients = cursor.fetchall()

    # Bar products for the order form
    cursor.execute("SELECT id, name, category, price, stock_quantity FROM products ORDER BY category, name")
    products = cursor.fetchall()
    for p in products:
        p["price"] = float(p["price"])

    # Orders of all active sessions, grouped by session id
    cursor.execute("""
        SELECT o.id, o.session_id, o.quantity, o.total_price, p.name
        FROM orders o
        JOIN products p ON o.product_id = p.id
        JOIN sessions s ON o.session_id = s.id
        WHERE s.status = 'active'
        ORDER BY o.id
    """)
    orders_by_session = {}
    for o in cursor.fetchall():
        orders_by_session.setdefault(o["session_id"], []).append({
            "id": o["id"],
            "name": o["name"],
            "quantity": o["quantity"],
            "total": float(o["total_price"])
        })

    cursor.close()
    conn.close()

    return templates.TemplateResponse("index.html", {
        "request": request,
        "seats": seats,
        "zones": zones,
        "tariffs": tariffs,
        "clients": clients,
        "products": products,
        "orders_by_session": orders_by_session
    })


@app.post("/start-session")
def start_session(
    seat_id: int = Form(...),
    client_id: int = Form(...),
    tariff_id: int = Form(...)
):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO sessions (start_time, status, seat_id, tariff_id, client_id) VALUES (NOW(), 'active', %s, %s, %s)",
        (seat_id, tariff_id, client_id)
    )
    cursor.execute("UPDATE seats SET status = 'occupied' WHERE id = %s", (seat_id,))

    conn.commit()
    cursor.close()
    conn.close()
    return RedirectResponse(url="/", status_code=303)


@app.post("/add-order")
def add_order(
    session_id: int = Form(...),
    product_id: int = Form(...),
    quantity: int = Form(...)
):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    error = ""

    cursor.execute("SELECT seat_id FROM sessions WHERE id = %s AND status = 'active'", (session_id,))
    sess = cursor.fetchone()

    cursor.execute("SELECT price, stock_quantity FROM products WHERE id = %s FOR UPDATE", (product_id,))
    prod = cursor.fetchone()

    if quantity < 1:
        error = "quantity"
    elif not sess or not prod:
        error = "notfound"
    elif prod["stock_quantity"] < quantity:
        error = "stock"
    else:
        total = prod["price"] * quantity
        cursor.execute(
            "INSERT INTO orders (quantity, total_price, session_id, product_id) VALUES (%s, %s, %s, %s)",
            (quantity, total, session_id, product_id)
        )
        cursor.execute(
            "UPDATE products SET stock_quantity = stock_quantity - %s WHERE id = %s",
            (quantity, product_id)
        )
        conn.commit()

    cursor.close()
    conn.close()

    params = []
    if sess:
        params.append("seat=%d" % sess["seat_id"])
    if error:
        params.append("error=" + error)
    url = "/"
    if params:
        url += "?" + "&".join(params)
    return RedirectResponse(url=url, status_code=303)


@app.post("/remove-order")
def remove_order(order_id: int = Form(...)):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT o.quantity, o.product_id, s.seat_id
        FROM orders o
        JOIN sessions s ON o.session_id = s.id
        WHERE o.id = %s AND s.status = 'active'
    """, (order_id,))
    row = cursor.fetchone()

    url = "/"
    if row:
        cursor.execute(
            "UPDATE products SET stock_quantity = stock_quantity + %s WHERE id = %s",
            (row["quantity"], row["product_id"])
        )
        cursor.execute("DELETE FROM orders WHERE id = %s", (order_id,))
        conn.commit()
        url = "/?seat=%d" % row["seat_id"]

    cursor.close()
    conn.close()
    return RedirectResponse(url=url, status_code=303)


@app.post("/finish-session")
def finish_session(session_id: int = Form(...)):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("UPDATE sessions SET end_time = NOW() WHERE id = %s", (session_id,))

    cursor.execute("""
        SELECT
            s.client_id, s.seat_id,
            t.price AS tariff_price,
            h.price_coefficient,
            GREATEST(1, CEIL(TIMESTAMPDIFF(MINUTE, s.start_time, s.end_time) / 60.0)) AS hours_played,
            COALESCE((SELECT SUM(total_price) FROM orders WHERE session_id = s.id), 0) AS bar_cost
        FROM sessions s
        JOIN tariffs t ON s.tariff_id = t.id
        JOIN seats st ON s.seat_id = st.id
        JOIN halls h ON st.hall_id = h.id
        WHERE s.id = %s
    """, (session_id,))
    info = cursor.fetchone()

    if info:
        time_cost = float(info["tariff_price"]) * float(info["price_coefficient"]) * int(info["hours_played"])
        total_cost = round(time_cost + float(info["bar_cost"]), 2)

        cursor.execute("UPDATE sessions SET status = 'finished' WHERE id = %s", (session_id,))
        cursor.execute("UPDATE clients SET deposit_balance = deposit_balance - %s WHERE id = %s", (total_cost, info["client_id"]))
        cursor.execute("UPDATE seats SET status = 'available' WHERE id = %s", (info["seat_id"],))

    conn.commit()
    cursor.close()
    conn.close()
    return RedirectResponse(url="/", status_code=303)
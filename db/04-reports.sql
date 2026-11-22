-- 04-reports.sql
-- Report queries (SELECT only). Safe to run on every start of the database (no data is changed).

-- R1. Selection and projection: clients with a high loyalty level
SELECT full_name, level, deposit_balance
FROM clients
WHERE level >= 3
ORDER BY level DESC;

-- R2. Join, selection and projection: stations with 32 GB RAM or more
SELECT s.number AS seat_number, h.name AS hall, p.cpu, p.gpu, p.ram_gb, s.status
FROM seats s
INNER JOIN halls h ON s.hall_id = h.id
INNER JOIN pc_specs p ON s.pc_id = p.id
WHERE p.ram_gb >= 32
ORDER BY h.name, s.number;

-- R3. Grouping without a condition: seats per hall
SELECT h.name AS hall,
       COUNT(s.id) AS seats_total,
       SUM(s.status = 'available') AS seats_available
FROM halls h
LEFT JOIN seats s ON s.hall_id = h.id
GROUP BY h.id, h.name
ORDER BY h.id;

-- R4. Grouping with a condition (HAVING): clients with two or more finished sessions
SELECT c.full_name, COUNT(s.id) AS finished_sessions
FROM clients c
INNER JOIN sessions s ON s.client_id = c.id
WHERE s.status = 'finished'
GROUP BY c.id, c.full_name
HAVING COUNT(s.id) >= 2;

-- R5. Aggregate functions in SELECT and HAVING: bar sales per product
SELECT p.name, p.category,
       SUM(o.quantity) AS units_sold,
       SUM(o.total_price) AS revenue
FROM orders o
INNER JOIN products p ON o.product_id = p.id
GROUP BY p.id, p.name, p.category
HAVING SUM(o.total_price) >= 60
ORDER BY revenue DESC;

-- R6. Total cost of a session = game time + bar (session no. 4)
SELECT s.id AS session_id,
       c.full_name AS client,
       ROUND(CEIL(TIMESTAMPDIFF(MINUTE, s.start_time, s.end_time) / 60.0) * t.price * h.price_coefficient, 2) AS time_cost,
       COALESCE((SELECT SUM(o.total_price) FROM orders o WHERE o.session_id = s.id), 0) AS bar_cost,
       ROUND(CEIL(TIMESTAMPDIFF(MINUTE, s.start_time, s.end_time) / 60.0) * t.price * h.price_coefficient, 2)
         + COALESCE((SELECT SUM(o.total_price) FROM orders o WHERE o.session_id = s.id), 0) AS total
FROM sessions s
INNER JOIN clients c ON s.client_id = c.id
INNER JOIN seats st ON s.seat_id = st.id
INNER JOIN halls h ON st.hall_id = h.id
INNER JOIN tariffs t ON s.tariff_id = t.id
WHERE s.id = 4;

-- R7. History of finished sessions of one client with the total (WITH ROLLUP), client no. 1
SELECT s.id AS session_id,
       ROUND(SUM(TIMESTAMPDIFF(HOUR, s.start_time, s.end_time) * t.price * h.price_coefficient), 2) AS time_cost
FROM sessions s
INNER JOIN seats st ON s.seat_id = st.id
INNER JOIN halls h ON st.hall_id = h.id
INNER JOIN tariffs t ON s.tariff_id = t.id
WHERE s.status = 'finished' AND s.client_id = 1
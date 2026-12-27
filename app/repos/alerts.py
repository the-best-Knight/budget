"""Phone alerts' SQL: the devices that turned them on, and what each one was already sent."""


def key(conn, make) -> str:
    """The server's signing key, made the first time it's needed."""
    row = conn.execute("SELECT value FROM server_settings WHERE key = 'PUSH_KEY'").fetchone()
    if row:
        return row[0]
    with conn:
        conn.execute("INSERT OR IGNORE INTO server_settings (key, value) VALUES ('PUSH_KEY', ?)", (make(),))
    return conn.execute("SELECT value FROM server_settings WHERE key = 'PUSH_KEY'").fetchone()[0]


def device(conn, hh, user_id, endpoint):
    row = conn.execute("SELECT * FROM push_devices WHERE household_id = ? AND user_id = ? AND endpoint = ?", (hh, user_id, endpoint)).fetchone()
    return dict(row) if row else None


def add(conn, hh, user_id, session, endpoint, p256dh, auth, bills, over, details) -> int:
    """This device, on. It's one phone or browser, so whoever had it on there before is replaced."""
    conn.execute("DELETE FROM push_devices WHERE endpoint = ? AND user_id != ?", (endpoint, user_id))
    conn.execute("INSERT INTO push_devices (household_id, user_id, session_hash, endpoint, p256dh, auth, bills, over, details) VALUES (?,?,?,?,?,?,?,?,?) "
                 "ON CONFLICT(endpoint) DO UPDATE SET household_id = excluded.household_id, session_hash = excluded.session_hash, p256dh = excluded.p256dh, "
                 "auth = excluded.auth, bills = excluded.bills, over = excluded.over, details = excluded.details",
                 (hh, user_id, session, endpoint, p256dh, auth, int(bills), int(over), int(details)))
    return conn.execute("SELECT id FROM push_devices WHERE endpoint = ?", (endpoint,)).fetchone()[0]


def count(conn, hh, user_id) -> int:
    return conn.execute("SELECT COUNT(*) FROM push_devices WHERE household_id = ? AND user_id = ?", (hh, user_id)).fetchone()[0]


def remove(conn, hh, user_id, endpoint) -> None:
    conn.execute("DELETE FROM push_devices WHERE household_id = ? AND user_id = ? AND endpoint = ?", (hh, user_id, endpoint))


def forget(conn, device_id) -> None:
    conn.execute("DELETE FROM push_devices WHERE id = ?", (device_id,))


def signed_in(conn, now, idle) -> list:
    """Every device to alert, for the whole server: only ones whose sign-in is still good. No session means
    Cloudflare Access does the signing in."""
    return [dict(r) for r in conn.execute(
        "SELECT d.* FROM push_devices d LEFT JOIN sessions s ON s.token_hash = d.session_hash "
        "WHERE d.session_hash IS NULL OR (s.expires_at > ? AND s.last_seen >= ?) ORDER BY d.household_id, d.id", (now, now - idle))]


def sent(conn, device_id) -> set:
    return {r[0] for r in conn.execute("SELECT key FROM alerts_sent WHERE device_id = ?", (device_id,))}


def mark_sent(conn, device_id, keys, now) -> None:
    conn.executemany("INSERT OR IGNORE INTO alerts_sent (device_id, key, at) VALUES (?,?,?)", [(device_id, k, now) for k in keys])


def unmark_sent(conn, device_id, keys) -> None:
    conn.executemany("DELETE FROM alerts_sent WHERE device_id = ? AND key = ?", [(device_id, k) for k in keys])


def clean(conn, before) -> None:
    conn.execute("DELETE FROM alerts_sent WHERE at < ?", (before,))

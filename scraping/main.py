import json
import sqlite3
import time
from datetime import datetime, timedelta
from scraping.cf_requests import request_without_auth

DB_PATH = "cf_ratings.db"
RATEDLIST_PATH = "ratedlist.json"
RATE_LIMIT_SECONDS = 2.1
LOG_INTERVAL = 100


def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS rating_changes (
            handle                  TEXT    NOT NULL,
            contestId               INTEGER NOT NULL,
            contestName             TEXT    NOT NULL,
            rank                    INTEGER NOT NULL,
            ratingUpdateTimeSeconds INTEGER NOT NULL,
            oldRating               INTEGER NOT NULL,
            newRating               INTEGER NOT NULL,
            PRIMARY KEY (handle, contestId)
        );

        CREATE TABLE IF NOT EXISTS fetch_progress (
            handle      TEXT    PRIMARY KEY,
            status      TEXT    NOT NULL,
            error_msg   TEXT,
            fetched_at  INTEGER NOT NULL
        );
    """)
    conn.commit()


def get_completed(conn):
    rows = conn.execute("SELECT handle FROM fetch_progress").fetchall()
    return {row[0] for row in rows}


def mark_done(conn, handle, status, error_msg=None):
    conn.execute(
        "INSERT OR REPLACE INTO fetch_progress (handle, status, error_msg, fetched_at) "
        "VALUES (?, ?, ?, ?)",
        (handle, status, error_msg, int(time.time()))
    )
    conn.commit()


def insert_changes(conn, handle, changes):
    rows = [
        (
            handle,
            c["contestId"],
            c["contestName"],
            c["rank"],
            c["ratingUpdateTimeSeconds"],
            c["oldRating"],
            c["newRating"],
        )
        for c in changes
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO rating_changes "
        "(handle, contestId, contestName, rank, ratingUpdateTimeSeconds, oldRating, newRating) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows
    )
    conn.commit()


def fetch_rating(handle):
    for attempt in range(3):
        try:
            response = request_without_auth("user.rating", f"handle={handle}")
            break
        except Exception as e:
            if attempt == 2:
                return ("error", f"Network exception after 3 tries: {e}")
            time.sleep(5 * (attempt + 1))

    if response.status_code != 200:
        return ("error", f"HTTP {response.status_code}")

    try:
        body = response.json()
    except Exception as e:
        return ("error", f"JSON parse error: {e}")

    if body.get("status") != "OK":
        comment = body.get("comment", "unknown")
        if "not found" in comment.lower() or "rating" in comment.lower():
            return ("no_history", None)
        return ("error", comment)

    result = body.get("result", [])
    if not result:
        return ("no_history", None)

    return ("ok", result)


def log_progress(done, total, done_this_session, start_time, handle):
    elapsed = time.time() - start_time
    rate = done_this_session / elapsed if elapsed > 0 else 0
    remaining = total - done
    eta_seconds = remaining / rate if rate > 0 else 0
    eta = str(timedelta(seconds=int(eta_seconds)))
    pct = 100 * done / total
    print(
        f"[{datetime.now().strftime('%H:%M:%S')}] "
        f"{done}/{total} ({pct:.1f}%) | "
        f"Rate: {rate:.2f}/s | ETA: {eta} | Last: {handle}",
        flush=True,
    )


def main():
    with open(RATEDLIST_PATH) as f:
        ratedlist = json.load(f)
    all_handles = [u["handle"] for u in ratedlist["result"]]
    total = len(all_handles)
    print(f"Loaded {total} handles from {RATEDLIST_PATH}")

    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    completed = get_completed(conn)
    remaining = [h for h in all_handles if h not in completed]
    print(f"Already done: {len(completed)} | Remaining: {len(remaining)}")

    if not remaining:
        print("All handles already fetched. Done.")
        conn.close()
        return

    start_time = time.time()
    done_this_session = 0

    for handle in remaining:
        loop_start = time.time()

        status, data = fetch_rating(handle)

        if status == "ok":
            insert_changes(conn, handle, data)
            mark_done(conn, handle, "ok")
        elif status == "no_history":
            mark_done(conn, handle, "no_history")
        else:
            print(f"  ERROR for {handle}: {data}", flush=True)
            mark_done(conn, handle, "error", error_msg=data)

        done_this_session += 1

        if done_this_session % LOG_INTERVAL == 0 or done_this_session == 1:
            log_progress(len(completed) + done_this_session, total, done_this_session, start_time, handle)

        elapsed = time.time() - loop_start
        time.sleep(max(0, RATE_LIMIT_SECONDS - elapsed))

    conn.close()
    print(f"\nFinished. Processed {done_this_session} handles this session.")


if __name__ == "__main__":
    main()

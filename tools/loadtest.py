"""Load test: many accounts editing shared timelines at the same time, each with a live WebSocket.

  .venv/bin/python tools/loadtest.py --url http://127.0.0.1:8549 --admin admin --password ... --users 500 \
      --timelines 10 --seconds 60 --edit-every 5

Setup (once per run, through the API): creates `lt-userN` accounts, `--timelines` timelines with 30 tasks each, and
shares each timeline with its group of users as editor. Then every user logs in, opens the timeline's WebSocket and,
for `--seconds`, changes a random task every ~`--edit-every` seconds (with its version) and follows the changes the
server announces. Reports latency percentiles, edits/s, conflicts (409, expected when two users hit the same task)
and errors. Use a test database only: it adds accounts and timelines.
"""
import argparse
import asyncio
import json
import random
import statistics
import time

import httpx
import websockets

H = {"x-milestone": "1"}


def pct(xs, p):
    if not xs:
        return 0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p / 100))]


async def setup(a):
    admin = httpx.AsyncClient(base_url=a.url, headers=H, timeout=60, verify=False)
    (await admin.post("/api/login", json={"username": a.admin, "password": a.password})).raise_for_status()
    sem = asyncio.Semaphore(20)

    async def mk(i):
        async with sem:
            await admin.post("/api/users", json={"username": f"lt-user{i}", "name": f"Load {i}", "password": "load-pass-1"})
    await asyncio.gather(*(mk(i) for i in range(a.users)))
    tids = []
    for k in range(a.timelines):
        tid = (await admin.post("/api/timelines", json={"name": f"Uji beban {k + 1}"})).json()["id"]
        prev = None
        for j in range(30):
            body = {"fields": {"name": f"Tugas {j + 1}", "start": "2027-01-04", "duration": random.randint(2, 10)}}
            if prev and j % 3:
                body["fields"]["preds"] = [{"id": prev, "type": "FS", "lag": 0}]
            prev = (await admin.post(f"/api/timelines/{tid}/tasks", json=body)).json()["id"]
        tids.append(tid)
    for i in range(a.users):
        await admin.put(f"/api/timelines/{tids[i % a.timelines]}/members", json={"username": f"lt-user{i}", "role": "editor"})
    await admin.aclose()
    return tids


async def user(i, tid, a, stats, stop_at):
    c = httpx.AsyncClient(base_url=a.url, headers=H, timeout=30, verify=False)
    try:
        t0 = time.perf_counter()
        r = await c.post("/api/login", json={"username": f"lt-user{i}", "password": "load-pass-1"})
        stats["login"].append(time.perf_counter() - t0)
        if r.status_code != 200:
            stats["errors"][f"login {r.status_code}"] = stats["errors"].get(f"login {r.status_code}", 0) + 1
            return
        tl = (await c.get(f"/api/timelines/{tid}")).json()
        tasks, rev = {t["id"]: t for t in tl["tasks"]}, tl["rev"]
        ws_url = a.url.replace("http", "ws", 1) + f"/ws/{tid}"
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
        async with websockets.connect(ws_url, additional_headers={"Cookie": cookie}, open_timeout=30) as ws:
            stats["ws_open"] += 1

            async def follow():
                nonlocal rev
                async for raw in ws:
                    m = json.loads(raw)
                    if m.get("type") == "rev" and m["rev"] > rev:
                        stats["notified"] += 1
                        if "tasks" in m and m.get("prev") == rev:  # change delivered in the message, no request needed
                            for t in m["tasks"]:
                                tasks[t["id"]] = t
                            rev = m["rev"]
                            continue
                        t1 = time.perf_counter()
                        d = (await c.get(f"/api/timelines/{tid}/changes", params={"since": rev})).json()
                        stats["changes"].append(time.perf_counter() - t1)
                        for t in d["tasks"]:
                            tasks[t["id"]] = t
                        rev = max(rev, d["rev"])
            fol = asyncio.create_task(follow())
            await asyncio.sleep(random.random() * a.edit_every)
            while time.time() < stop_at:
                leaves = [t for t in tasks.values() if not t["parent"] and not t["deleted"]]
                t = random.choice(leaves)
                t1 = time.perf_counter()
                r = await c.patch(f"/api/timelines/{tid}/tasks/{t['id']}", json={"version": t["version"], "fields": {"pct": random.randint(0, 100)}})
                stats["edit"].append(time.perf_counter() - t1)
                if r.status_code == 200:
                    stats["ok"] += 1
                    tasks[t["id"]] = r.json()["task"]
                elif r.status_code == 409:
                    stats["conflict"] += 1
                    tasks[t["id"]] = r.json()["task"]
                else:
                    stats["errors"][f"edit {r.status_code}"] = stats["errors"].get(f"edit {r.status_code}", 0) + 1
                await asyncio.sleep(a.edit_every * (0.5 + random.random()))
            fol.cancel()
    except Exception as e:  # counted, the run goes on
        k = type(e).__name__
        stats["errors"][k] = stats["errors"].get(k, 0) + 1
    finally:
        await c.aclose()


async def main(a):
    t0 = time.time()
    tids = await setup(a)
    print(f"setup: {a.users} akun, {len(tids)} timeline x 30 tugas dalam {time.time() - t0:.0f} s")
    stats = {"login": [], "edit": [], "changes": [], "ok": 0, "conflict": 0, "notified": 0, "ws_open": 0, "errors": {}}
    start = time.time()
    stop_at = start + a.seconds
    await asyncio.gather(*(user(i, tids[i % len(tids)], a, stats, stop_at) for i in range(a.users)))
    dur = time.time() - start
    ms = lambda xs, p: f"{pct(xs, p) * 1000:.0f} ms"  # noqa: E731
    print(f"durasi {dur:.0f} s · WebSocket terbuka {stats['ws_open']}/{a.users}")
    print(f"login  p50 {ms(stats['login'], 50)} p95 {ms(stats['login'], 95)}")
    print(f"edit   {len(stats['edit'])} total, {len(stats['edit']) / max(1, dur - a.edit_every):.1f}/s · berhasil {stats['ok']} · bentrok 409 {stats['conflict']}"
          f" · p50 {ms(stats['edit'], 50)} p95 {ms(stats['edit'], 95)} p99 {ms(stats['edit'], 99)} max {ms(stats['edit'], 100)}")
    print(f"notifikasi {stats['notified']} · ambil ulang {len(stats['changes'])} kali · p50 {ms(stats['changes'], 50)} p95 {ms(stats['changes'], 95)}")
    print(f"error: {stats['errors'] or 'tidak ada'}")
    if stats["edit"]:
        print(f"rata-rata edit {statistics.mean(stats['edit']) * 1000:.0f} ms")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8549")
    p.add_argument("--admin", default="admin")
    p.add_argument("--password", required=True)
    p.add_argument("--users", type=int, default=500)
    p.add_argument("--timelines", type=int, default=10)
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--edit-every", type=float, default=5.0)
    asyncio.run(main(p.parse_args()))

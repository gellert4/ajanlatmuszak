"""Ajánlatműszak: helyi ajánlat-utánkövető demó. Indítás: python demo.py"""
import csv
import io
import sqlite3
import webbrowser
from contextlib import contextmanager
from datetime import date, timedelta
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs


ROOT = Path(__file__).resolve().parent
DB = ROOT / "ajanlatok.sqlite"


@contextmanager
def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS quotes(
        id INTEGER PRIMARY KEY, client TEXT NOT NULL, job TEXT NOT NULL,
        amount INTEGER NOT NULL, due TEXT NOT NULL, state TEXT DEFAULT 'Nyitott')""")
    try:
        with db:
            yield db
    finally:
        db.close()


def page(rows):
    today = date.today().isoformat()
    cards = []
    for r in rows:
        name, job = escape(r["client"]), escape(r["job"])
        state = escape(r["state"])
        due = r["due"]
        when = "Ma keresendő" if due <= today and state == "Nyitott" else state
        actions = ""
        if state == "Nyitott":
            actions = f"""<details><summary>Telefon / üzenettervezet</summary><p>Kedves {name}!
            A következő munkára küldött ajánlatunkkal kapcsolatban keresem: {job}.
            Van kérdése, vagy egyeztethetünk időpontot?</p></details>
            <form method="post"><input type="hidden" name="id" value="{r['id']}">
            <button name="action" value="later">Egyeztettem · új keresés 3 nap múlva</button>
            <button name="action" value="won">Megrendelte</button>
            <button name="action" value="lost">Lezárva</button></form>"""
        cards.append(f"<article><small>{when} · {due}</small><h2>{name}</h2><p>{job} · <b>{r['amount']:,} Ft</b></p>{actions}</article>")
    return """<!doctype html><html lang="hu"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Ajánlatműszak</title>
    <style>*{box-sizing:border-box}body{max-width:780px;margin:40px auto;padding:0 16px;background:#f2efe9;color:#242920;font:16px/1.5 system-ui}h1{font-size:clamp(36px,8vw,60px);letter-spacing:-.07em;margin:0}article,section{background:white;border:1px solid #d5d6c9;border-radius:12px;padding:20px;margin:14px 0}h2{margin:4px 0}input,button{padding:9px;margin:4px;border:1px solid #bdc4b5;border-radius:6px;max-width:100%}button{background:#234939;color:white;cursor:pointer}small{color:#396746;font-weight:bold}summary{cursor:pointer}</style>
    <h1>Ajánlatműszak</h1><p>Kinek kell ma visszaszólni, és melyik ajánlatból lett munka?</p>
    <section><details><summary>Új kiküldött ajánlat rögzítése</summary><form method="post"><input required name="client" placeholder="Ügyfél neve" maxlength="100"><input required name="job" placeholder="Munka" maxlength="200"><input required type="number" min="1" name="amount" placeholder="Összeg (Ft)"><label>Következő keresés <input type="date" name="due" required></label><button name="action" value="add">Mentés</button></form></details></section>""" + "".join(cards) + '<a href="/export.csv">Ajánlatok letöltése CSV-ben</a></html>'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/export.csv"):
            return self.send_error(404)
        with connect() as db:
            rows = db.execute("SELECT * FROM quotes ORDER BY state!='Nyitott', due, id").fetchall()
        if self.path == "/export.csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Ügyfél", "Munka", "Ft", "Határidő", "Állapot"])
            for r in rows:
                writer.writerow([("'" + v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v) for v in tuple(r)[1:]])
            content, mime = buf.getvalue().encode("utf-8-sig"), "text/csv"
        else:
            content, mime = page(rows).encode(), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        if self.path != "/" or self.headers.get("Origin") not in (None, "http://127.0.0.1:8765"):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length < 8192:
                return self.send_error(413)
            data = {k:v[0].strip() for k,v in parse_qs(self.rfile.read(length).decode()).items()}
            action = data["action"]
            with connect() as db:
                if action == "add":
                    if not (0 < len(data["client"]) <= 100 and 0 < len(data["job"]) <= 200 and 0 < int(data["amount"]) <= 10**12):
                        raise ValueError()
                    db.execute("INSERT INTO quotes(client,job,amount,due) VALUES(?,?,?,?)",(data["client"],data["job"],int(data["amount"]),date.fromisoformat(data["due"]).isoformat()))
                elif action == "later":
                    db.execute("UPDATE quotes SET due=? WHERE id=? AND state='Nyitott'",(date.today()+timedelta(days=3),int(data["id"])))
                else:
                    db.execute("UPDATE quotes SET state=? WHERE id=? AND state='Nyitott'",({"won":"Megrendelve","lost":"Lezárva"}[action],int(data["id"])))
        except (ValueError, KeyError):
            return self.send_error(400)
        self.send_response(303)
        self.send_header("Location","/")
        self.end_headers()


if __name__ == "__main__":
    with connect() as db:
        if not db.execute("SELECT 1 FROM quotes LIMIT 1").fetchone():
            db.execute("INSERT INTO quotes(client,job,amount,due) VALUES(?,?,?,?)",("Minta Műhely","Műhelyvilágítás cseréje",148000,date.today()))
    with HTTPServer(("127.0.0.1",8765),Handler) as server:
        webbrowser.open("http://127.0.0.1:8765")
        server.serve_forever()

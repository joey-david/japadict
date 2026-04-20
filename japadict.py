#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
import urllib.request

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.styles import Style


DEFAULT_DB = os.path.join(
    os.path.expanduser("~"), ".local", "share", "japadict", "japadict.db"
)
IME_JP = os.getenv("JAPADICT_IME_JP", "mozc")
IME_US = os.getenv("JAPADICT_IME_US", "keyboard-us")
IME_ENABLED = os.getenv("JAPADICT_IME", "1") != "0"


try:
    from pykakasi import Kakasi

    _kks = Kakasi()

    def to_hiragana(text: str) -> str:
        if not text:
            return ""
        parts = _kks.convert(text)
        return "".join(part.get("hira", "") for part in parts)

except Exception:

    def to_hiragana(text: str) -> str:
        return ""


_translation_cache = {}


def fetch_translation(jp: str) -> str:
    if not jp:
        return ""
    cached = _translation_cache.get(jp)
    if cached is not None:
        return cached

    url = "https://jisho.org/api/v1/search/words?keyword=" + urllib.parse.quote(jp)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "japadict/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("data") or []
        if not items:
            _translation_cache[jp] = ""
            return ""
        senses = items[0].get("senses") or []
        if not senses:
            _translation_cache[jp] = ""
            return ""
        definitions = senses[0].get("english_definitions") or []
        result = ", ".join(definitions[:6])
        _translation_cache[jp] = result
        return result
    except Exception:
        _translation_cache[jp] = ""
        return ""


def switch_ime(name: str) -> None:
    if not IME_ENABLED:
        return
    if not shutil.which("fcitx5-remote"):
        return
    subprocess.run(
        ["fcitx5-remote", "-s", name],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def ensure_db(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS entries (
            jp TEXT PRIMARY KEY,
            en TEXT NOT NULL,
            kana TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(entries)")}
    if "kana" not in cols:
        conn.execute("ALTER TABLE entries ADD COLUMN kana TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_jp ON entries(jp);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_en ON entries(en);")
    return conn


def normalize_kana(jp: str, kana: str) -> str:
    if kana:
        return kana
    if not jp:
        return ""
    kana = to_hiragana(jp)
    return kana or ""


def get_entry(conn: sqlite3.Connection, lock: threading.Lock, jp: str):
    with lock:
        row = conn.execute(
            "SELECT jp, en, kana FROM entries WHERE jp = ?",
            (jp,),
        ).fetchone()
    if row is None:
        return None
    jp_text, en, kana = row
    kana = normalize_kana(jp_text, kana)
    if kana and row[2] != kana:
        with lock:
            conn.execute("UPDATE entries SET kana = ? WHERE jp = ?", (kana, jp_text))
            conn.commit()
    return (jp_text, en, kana)


def find_entries_by_jp(conn: sqlite3.Connection, lock: threading.Lock, prefix: str, limit=12):
    like = prefix + "%"
    with lock:
        rows = conn.execute(
            """
            SELECT jp, en, kana
            FROM entries
            WHERE jp LIKE ?
            ORDER BY length(jp), jp
            LIMIT ?
            """,
            (like, limit),
        ).fetchall()
    results = []
    for jp, en, kana in rows:
        kana = normalize_kana(jp, kana)
        results.append((jp, en, kana))
    return results


def find_entries_by_en(conn: sqlite3.Connection, lock: threading.Lock, prefix: str, limit=12):
    like = prefix + "%"
    with lock:
        rows = conn.execute(
            """
            SELECT jp, en, kana
            FROM entries
            WHERE en LIKE ?
            ORDER BY length(en), en
            LIMIT ?
            """,
            (like, limit),
        ).fetchall()
    results = []
    for jp, en, kana in rows:
        kana = normalize_kana(jp, kana)
        results.append((jp, en, kana))
    return results


def insert_entry(conn: sqlite3.Connection, lock: threading.Lock, jp: str, en: str, kana: str):
    with lock:
        conn.execute(
            "INSERT INTO entries (jp, en, kana) VALUES (?, ?, ?)",
            (jp, en, kana or None),
        )
        conn.commit()


def format_entry(jp: str, en: str, kana: str) -> str:
    if kana and kana != jp:
        jp_display = f"{jp}^{kana}"
    else:
        jp_display = jp
    return f"{jp_display} - {en}"


def format_entry_fragments(jp: str, en: str, kana: str):
    fragments = [("class:jp", jp)]
    if kana and kana != jp:
        fragments.append(("class:reading", f"^{kana}"))
    fragments.append(("class:sep", " - "))
    fragments.append(("class:en", en))
    return fragments


class AppState:
    def __init__(self):
        self.mode = "jp"
        self.pending_jp = ""
        self.pending_kana = ""
        self.matches = []
        self.reading = ""
        self.status = "Ready."
        self.last_entry = ""


def export_entries(conn: sqlite3.Connection, path: str):
    ext = os.path.splitext(path)[1].lower()
    with open(path, "w", encoding="utf-8") as f:
        if ext == ".jsonl":
            for jp, en, kana in conn.execute(
                "SELECT jp, en, kana FROM entries ORDER BY jp"
            ):
                f.write(
                    json.dumps(
                        {"jp": jp, "kana": kana or "", "en": en},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        else:
            f.write("jp,kana,en\n")
            for jp, en, kana in conn.execute(
                "SELECT jp, en, kana FROM entries ORDER BY jp"
            ):
                jp_csv = jp.replace('"', '""')
                en_csv = en.replace('"', '""')
                kana_csv = (kana or "").replace('"', '""')
                f.write(f'"{jp_csv}","{kana_csv}","{en_csv}"\n')


def run_repl(db_path: str) -> int:
    conn = ensure_db(db_path)
    lock = threading.Lock()
    state = AppState()

    input_buffer = Buffer(multiline=False)

    def set_mode(mode: str):
        state.mode = mode
        if mode == "jp":
            switch_ime(IME_JP)
        else:
            switch_ime(IME_US)

    def refresh_matches(text: str):
        if state.mode != "jp":
            state.matches = []
            state.reading = ""
            return
        if not text:
            state.matches = []
            state.reading = ""
            return
        if text.isascii():
            state.matches = find_entries_by_en(conn, lock, text)
            state.reading = ""
        else:
            state.matches = find_entries_by_jp(conn, lock, text)
            state.reading = normalize_kana(text, "")

    def get_header():
        mode_label = "JP" if state.mode == "jp" else "EN"
        return [
            ("class:title", " japadict "),
            ("class:accent", f" [{mode_label}] "),
            ("class:muted", "  Ctrl+C: quit  Ctrl+D: clear  Enter: save/next"),
        ]

    def get_prompt():
        return [("class:prompt", "JP> " if state.mode == "jp" else "EN> ")]

    def get_status():
        return [("class:status", f" {state.status} ")]

    def get_body_text():
        lines = []
        if state.mode == "jp":
            if state.reading:
                lines.append(("class:info", "Reading: "))
                lines.append(("class:reading", f"{state.reading}\n"))
        if state.pending_jp:
            jp_line = state.pending_jp
            if state.pending_kana and state.pending_kana != state.pending_jp:
                jp_line = f"{state.pending_jp}^{state.pending_kana}"
            lines.append(("class:info", f"Pending: {jp_line}\n"))
        if state.last_entry:
            lines.append(("class:info", f"Last: {state.last_entry}\n"))
        if state.matches:
            if lines:
                lines.append(("", "\n"))
            for idx, (jp, en, kana) in enumerate(state.matches):
                lines.extend(format_entry_fragments(jp, en, kana))
                if idx != len(state.matches) - 1:
                    lines.append(("", "\n"))
        elif not lines:
            return [("class:muted", "Type to search or add.")]
        if lines:
            lines[-1] = (lines[-1][0], lines[-1][1].rstrip("\n"))
        return lines

    def handle_jp_enter(text: str):
        if not text:
            return
        if text.isascii():
            matches = find_entries_by_en(conn, lock, text)
            if matches:
                state.status = f"{len(matches)} English match(es)."
            else:
                state.status = "No English matches."
            input_buffer.text = ""
            return

        existing = get_entry(conn, lock, text)
        if existing:
            jp, en, kana = existing
            state.last_entry = format_entry(jp, en, kana)
            state.status = "Already saved."
            input_buffer.text = ""
            return

        state.pending_jp = text
        state.pending_kana = normalize_kana(text, "")
        state.status = "Looking up translation..."
        app.invalidate()
        suggestion = fetch_translation(text)
        state.status = "Edit translation and press Enter to save."
        input_buffer.text = suggestion
        input_buffer.cursor_position = len(input_buffer.text)
        set_mode("en")

    def handle_en_enter(text: str):
        if not state.pending_jp:
            set_mode("jp")
            input_buffer.text = ""
            return
        if not text:
            state.status = "Empty translation. Entry not saved."
            state.pending_jp = ""
            state.pending_kana = ""
            input_buffer.text = ""
            set_mode("jp")
            return
        try:
            insert_entry(conn, lock, state.pending_jp, text, state.pending_kana)
            state.last_entry = format_entry(state.pending_jp, text, state.pending_kana)
            state.status = "Saved."
        except sqlite3.IntegrityError:
            state.status = "Entry already exists."
        state.pending_jp = ""
        state.pending_kana = ""
        input_buffer.text = ""
        set_mode("jp")

    def on_change(_):
        text = input_buffer.text.strip()
        refresh_matches(text)
        app.invalidate()

    input_buffer.on_text_changed += on_change

    kb = KeyBindings()

    @kb.add("c-c")
    @kb.add("c-q")
    def _(event):
        event.app.exit()

    @kb.add("c-d")
    def _(event):
        input_buffer.text = ""
        state.pending_jp = ""
        state.pending_kana = ""
        state.reading = ""
        state.matches = []
        set_mode("jp")
        state.status = "Cleared entry."
        refresh_matches("")

    @kb.add("enter")
    def _(event):
        text = input_buffer.text.strip()
        if state.mode == "jp":
            handle_jp_enter(text)
        else:
            handle_en_enter(text)
        refresh_matches("")
        event.app.invalidate()

    header = Window(FormattedTextControl(get_header), height=1)
    prompt = Window(FormattedTextControl(get_prompt), height=1)
    input_line = Window(BufferControl(buffer=input_buffer), height=1)
    status = Window(FormattedTextControl(get_status), height=1)

    body = Window(
        FormattedTextControl(get_body_text),
        wrap_lines=True,
    )

    root = HSplit([header, body, prompt, input_line, status])

    style = Style.from_dict(
        {
            "title": "bold #1a1a1a bg:#7dd3fc",
            "accent": "bold #0f172a bg:#bae6fd",
            "prompt": "bold #38bdf8",
            "status": "#cbd5f5 bg:#0f172a",
            "jp": "bold #e2e8f0",
            "reading": "#93c5fd",
            "sep": "#475569",
            "en": "#f8fafc",
            "info": "#93c5fd",
            "muted": "#64748b",
        }
    )

    app = Application(
        layout=Layout(root, focused_element=input_line),
        key_bindings=kb,
        full_screen=True,
        style=style,
    )

    set_mode("jp")
    refresh_matches("")
    try:
        app.run()
    finally:
        switch_ime(IME_US)
        conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fast JP vocab capture tool.")
    parser.add_argument("--db", default=DEFAULT_DB, help="Path to the sqlite db.")
    parser.add_argument(
        "--export",
        help="Export dictionary to .jsonl or .csv and exit.",
    )
    args = parser.parse_args()

    if args.export:
        conn = ensure_db(args.db)
        export_entries(conn, args.export)
        conn.close()
        return 0

    return run_repl(args.db)


if __name__ == "__main__":
    sys.exit(main())

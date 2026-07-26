# japadict

Fast JP vocab capture CLI with live prefix lookup.

Usage
- Run: `japadict` (systemwide)
- Export: `python japadict.py --export out.jsonl`
  - Use `.jsonl` for JSON lines or any other extension for CSV.
- Tip: in `JP>` prompt, typing ASCII does an English lookup and shows matching JP entries.
- New entries auto-fill a translation from Jisho (edit and press Enter to save).
- Press `F2` for `sync dict to anki`.
  - Syncs every saved dictionary entry to Anki.
  - Creates notes only for entries that do not already exist in Anki.
  - In `EN>` mode: saves the current translation first, then syncs the whole dictionary.

Storage
- SQLite: `~/.local/share/japadict/japadict.db`
- Instant prefix lookup via indexed `jp` and `en` columns.

Anki sync
- Requires Anki Desktop running with AnkiConnect reachable, usually at `http://127.0.0.1:8765`.
- `F2` will launch Anki automatically if needed, wait for AnkiConnect, sync the dictionary, then close Anki again if `japadict` was the one that started it.
- Default deck/model/tags:
  - `JAPADICT_ANKI_DECK` default: `japanese`
  - `JAPADICT_ANKI_MODEL` default: `Basic`
  - `JAPADICT_ANKI_TAGS` default: `japadict,japanese,vocab`
  - `JAPADICT_ANKI_SYNC_AFTER_ADD` default: `1`
- `JAPADICT_ANKI_URL` default: `http://127.0.0.1:8765`
- `JAPADICT_ANKI_BIN` default: resolved `anki` binary
- `JAPADICT_ANKI_START_TIMEOUT` default: `20`
- The card uses `Front=<jp>` and `Back=<kana + translation>` with duplicate protection enabled.
- Bulk sync checks all local entries, adds only the missing notes, and syncs once at the end.

IME switching
- Uses `fcitx5-remote` to switch IME while prompting.
- Env overrides:
  - `JAPADICT_IME_JP` (default: `mozc`)
  - `JAPADICT_IME_US` (default: `keyboard-us`)
  - `JAPADICT_IME=0` to disable switching

Dependencies
- `prompt_toolkit`
- `pykakasi` (for kana readings)

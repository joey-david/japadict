# japadict

Fast JP vocab capture CLI with live prefix lookup.

Usage
- Run: `japadict` (systemwide)
- Export: `python japadict.py --export out.jsonl`
  - Use `.jsonl` for JSON lines or any other extension for CSV.
- Tip: in `JP>` prompt, typing ASCII does an English lookup and shows matching JP entries.
- New entries auto-fill a translation from Jisho (edit and press Enter to save).

Storage
- SQLite: `~/.local/share/japadict/japadict.db`
- Instant prefix lookup via indexed `jp` and `en` columns.

IME switching
- Uses `fcitx5-remote` to switch IME while prompting.
- Env overrides:
  - `JAPADICT_IME_JP` (default: `mozc`)
  - `JAPADICT_IME_US` (default: `keyboard-us`)
  - `JAPADICT_IME=0` to disable switching

Dependencies
- `prompt_toolkit`
- `pykakasi` (for kana readings)

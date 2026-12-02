# File changes that uninstall undoes

Uninstall puts back what Polytropos changed. For `config.yaml` it uses the config changes that `hermes config set` writes and `state.record_config_change` records. A control that writes anywhere else, such as ponytail's level in its `config.json`, rtk's settings in its `config.toml` or a variable in the profile's `.env`, uses `plugins/polytropos/filechanges.py` instead, so uninstall can undo that change too. It covers Polytropos 0.4.x.

## Making a change

```python
from polytropos import filechanges, state as record
from polytropos.state import load_state, save_state

with record.lock():  # raises record.Busy at once while a hermes polytropos command holds it
    state = load_state()
    filechanges.change(state, str(home), Path.home() / ".config" / "ponytail" / "config.json", "lite", key="defaultMode")
    filechanges.change(state, str(home), rtk_config, ["ls", "cat"], key="hooks.exclude_commands")
    filechanges.change(state, str(home), home / ".env", str(home / "rtk.db"), key="RTK_DB_PATH")
    filechanges.change(state, str(home), project / "AGENTS.md", new_text)  # a whole file
    save_state(state)
```

`change(state, profile, path, new, key=None)` writes the change and records it under the profile; the caller saves the state. The profile is the Hermes home as a string, as everywhere in `state.json`. Hold `state.lock()` from the load to the save, as the commands that change `state.json` do, so a command that runs meanwhile does not write over the record ([Jobs](actions.md#jobs) has the rest). Inside a `hermes polytropos` command that already holds it, such as `install`, do not take it again: a second hold in the same process is refused too.

| `key` | `new` | The file |
|---|---|---|
| `None` | The whole text | Any text file but a `.env` file. Its text comes back byte for byte, line ends included. |
| A top-level key | A JSON value | A `.json` file that holds an object. The file is written again with an indent of 2, in the file's line ends (CRLF when it has one), with a final line end only when the file had one. |
| `table.key`, or `key` at the top | A string, number, boolean or flat array | A `.toml` file. Only the key's line changes, and it keeps its indent, its spacing around `=` and a comment after the value. A key in a new table adds the table at the end. |
| A variable name | One line of text | A `.env` file. Only the last definition of the variable changes, the one that counts, as in a shell, and it keeps an `export ` before it. An earlier definition stays. A new variable goes at the end. |

In a `.toml` or `.env` file every other line stays as it was, with its own line end. A new line gets the file's line end (CRLF when the file has one), and a file without a final line end stays without one.

It raises `ValueError`, and writes and records nothing, when:

- the key's name looks like a secret (it holds `key`, `token`, `secret`, `passw`, `credential` or `auth`), or the change is a whole `.env` file: `state.json` must never hold a secret, and both would put one there;
- the key is in a file other than `.json`, `.toml` or `.env`, the file does not parse, or the place of the key is not an object or a table;
- the value cannot be written: a TOML value spread over several lines, a table or `null` in TOML, a `.env` value with a line break.

A missing file is created with mode 0600, and an existing one keeps its mode. Each write replaces the file in one step. An `OSError` from the file comes through as it is.

## The record

```json
{"profiles": {"/home/me/.hermes": {"file_changes": [
  {"path": "/home/me/.config/ponytail/config.json", "key": "defaultMode", "created": true, "new": "lite"},
  {"path": "/home/me/.hermes/.env", "key": "RTK_DB_PATH", "old": "/data/rtk.db", "new": "/home/me/.hermes/rtk.db"}
]}}}
```

`old` is there only when there was an old value; without it the file or the key was not there. `created` marks a key that came with its file. When the same path and key change twice, the first `old` stays and `new` follows the last change, as with config changes. The record holds the values of the changed keys only, never another key of the file.

## Uninstall

`hermes polytropos uninstall` undoes the file changes of the profile, newest first, after the config changes and integrations:

- When the file still holds what Polytropos wrote, the old value comes back. A key without `old` goes, and a file without `old` is deleted. A file that came with its key (`created`) is deleted when nothing else is left in it.
- When the file holds the old value already, nothing happens.
- When the value changed since, by hand or by another program, uninstall prints `<key> in <path> was changed after Polytropos changed it, so uninstall leaves it as it is.` and leaves it. A file that no longer parses, or a value that is now written in a form Polytropos does not change, such as a TOML array over several lines, is left the same way, with `<key> in <path> no longer reads as Polytropos wrote it, so uninstall leaves it as it is.`
- In a `.env` file, removing the variable that Polytropos added removes its last definition only. An earlier definition, which the user added since, then counts again and stays.
- When a write fails, uninstall prints `Restoring <key> in <path> failed: <error type>. The next uninstall tries again.`, keeps the record and exits with status 1.

The record goes in all cases but the last. Uninstall prints paths and key names, never values.

A key's old value comes back; the rest of a JSON file comes back as the same object, though not with its old layout, and a TOML table that Polytropos added stays, empty.

## Tests

`tests/test_cli_file_changes.py`.

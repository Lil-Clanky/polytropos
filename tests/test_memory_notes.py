"""The notes folder as a graph: links, tags and aliases read from the Markdown, never from outside the folder."""

import json
import os

import pytest

from polytropos import notes


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_a_note_gives_its_links_tags_and_aliases():
    text = ("---\ntags: [Travel, project/lisbon]\naliases: Lisboa, Trip\n---\n# Plan\n"
            "See [[Budget]], [[Flights|the flights]], [[Hotel#Rooms]], [[Hotel^abc]], ![[map.png]] and [[#Plan]].\n"
            "Also [the list](lists/packing%20list.md), [web](https://example.com/a.md) #todo #2026 #nested/tag.\n"
            "An address http://x.com/#anchor is no tag, nor a heading:\n## Section\n"
            "`[[Inline code]] #code`\n```\n[[Fenced]] #fenced\n```\n[[Budget]] again\n")
    parsed = notes.parse(text)
    assert parsed["links"] == [["wiki", "Budget"], ["wiki", "Flights|the flights"], ["wiki", "Hotel#Rooms"],
                               ["wiki", "Hotel^abc"], ["wiki", "map.png"], ["wiki", "#Plan"],
                               ["md", "lists/packing%20list.md"], ["md", "https://example.com/a.md"]]
    assert parsed["tags"] == ["travel", "project/lisbon", "todo", "nested/tag"]
    assert parsed["aliases"] == ["Lisboa", "Trip"]
    assert notes.parse("---\ntags: [unclosed\n---\n[[Still read]]")["links"] == [["wiki", "Still read"]]


def test_links_resolve_by_name_as_obsidian_does_and_unknown_names_become_ghosts(tmp_path):
    root = tmp_path / "vault"
    write(root, "Budget.md", "money")
    write(root, "Hotel.md", "the other hotel")
    write(root, "trips/Hotel.md", "[[Lisbon]]")
    write(root, "trips/sub/Deep.md", "deep")
    write(root, "trips/Lisbon.md", "[[Budget]] [x](../Budget.md) [[Hotel]] [[sub/Deep]] [[Missing note]] [[map.png]] "
                                   "[[../../etc/passwd]] [y](../../outside.md) [z](/etc/x.md) [[C:/Users/me/x]]")
    write(root, ".obsidian/workspace.md", "[[Budget]]")  # Obsidian's own files: a dot folder is skipped
    scan = notes.read(tmp_path / "home", root)
    assert sorted(scan["notes"]) == ["Budget.md", "Hotel.md", "trips/Hotel.md", "trips/Lisbon.md", "trips/sub/Deep.md"]
    counts, ghosts = notes.links(scan["notes"])
    assert counts[("trips/Lisbon.md", "n:Budget.md")] == 2  # the wikilink and the Markdown link
    assert counts[("trips/Lisbon.md", "n:trips/Hotel.md")] == 1  # the note in the same folder wins
    assert counts[("trips/Lisbon.md", "n:trips/sub/Deep.md")] == 1
    assert ghosts == {"g:missing note": "Missing note"}  # no attachment, and no way out of the folder
    assert counts[("trips/Hotel.md", "n:trips/Lisbon.md")] == 1 and sum(counts.values()) == 6


def test_a_relative_wikilink_resolves_from_the_linking_notes_folder(tmp_path):
    root = tmp_path / "vault"
    write(root, "Budget.md", "another budget")
    write(root, "Projects/Budget.md", "")
    write(root, "Notes/Ideas.md", "")
    write(root, "Notes/Plan.md", "[[../Projects/Budget]] [[./Ideas|ideas]] [[../Gone]] [[../../outside]]")
    counts, ghosts = notes.links(notes.read(tmp_path / "home", root)["notes"])
    assert counts == {("Notes/Plan.md", "n:Projects/Budget.md"): 1, ("Notes/Plan.md", "n:Notes/Ideas.md"): 1,
                      ("Notes/Plan.md", "g:gone"): 1}  # the path the link names, not another Budget
    assert ghosts == {"g:gone": "Gone"}  # and no way out of the folder


def test_the_scan_reads_only_new_and_changed_notes_and_follows_a_rename(tmp_path, monkeypatch):
    home, root = tmp_path / "home", tmp_path / "vault"
    home.mkdir()
    write(root, "a.md", "[[b]] #one")
    write(root, "b.md", "back to [[a]]")
    first = notes.read(home, root)
    cache = json.loads((home / "plugin-data" / "polytropos" / "notes-cache.json").read_text(encoding="utf-8"))
    assert sorted(cache["notes"]) == ["a.md", "b.md"]
    reads = []
    real = notes._read
    monkeypatch.setattr(notes, "_read", lambda *a: reads.append(a[0]) or real(*a))
    assert notes.read(home, root)["notes"] == first["notes"] and reads == []  # nothing changed, nothing read
    os.rename(root / "b.md", root / "c.md")
    scan = notes.read(home, root)
    assert sorted(scan["notes"]) == ["a.md", "c.md"] and len(reads) == 1  # only the renamed note is read again
    counts, ghosts = notes.links(scan["notes"])
    assert ghosts == {"g:b": "b"} and counts[("c.md", "n:a.md")] == 1  # links to the old name point nowhere now
    assert notes.read(home, tmp_path / "gone") == {"exists": False, "notes": {}, "count": 0, "newest": None,
                                                  "truncated": False}


def test_the_walk_never_leaves_the_folder_and_lists_a_huge_note_unread(tmp_path, monkeypatch):
    root, outside = tmp_path / "vault", tmp_path / "private"
    write(root, "inside.md", "[[secret]] #mine")
    write(outside, "secret.md", "[[inside]] #private")
    try:
        (root / "linked").symlink_to(outside, target_is_directory=True)
        (root / "secret.md").symlink_to(outside / "secret.md")
        (root / "again.md").symlink_to(root / "inside.md")
    except OSError:
        pytest.skip("this system makes no symlinks")
    monkeypatch.setattr(notes, "MAX_BYTES", 100)
    write(root, "huge.md", "[[inside]] " + "x" * 200)
    scan = notes.read(tmp_path / "home", root)
    assert sorted(scan["notes"]) == ["again.md", "huge.md", "inside.md"]  # a link to a note in the folder is one
    assert scan["notes"]["huge.md"]["large"] and scan["notes"]["huge.md"]["links"] == []
    assert "private" not in json.dumps(scan) and str(outside) not in json.dumps(scan)
    assert notes.text(root, "inside.md") == {"path": "inside.md", "text": "[[secret]] #mine"}
    for path in ("secret.md", "linked/secret.md"):
        with pytest.raises(LookupError):
            notes.text(root, path)
    for path in ("../private/secret.md", "/etc/passwd.md", ".obsidian/x.md", "a\\b.md", "inside.txt", "huge.md"):
        with pytest.raises(ValueError):
            notes.text(root, path)


def test_the_part_shows_bridged_notes_first_then_the_most_linked(tmp_path):
    root = tmp_path / "vault"
    write(root, "hub.md", "[[a]] [[b]] [[c]] #x")
    write(root, "a.md", "[[hub]]")
    write(root, "b.md", "")
    write(root, "c.md", "[[ghost]] #x #y")
    part = notes.part(notes.read(tmp_path / "home", root), limit=2, first={"c.md"})
    assert [n["id"] for n in part["nodes"]] == ["n:c.md", "n:hub.md", "g:ghost", "t:x", "t:y"]
    assert part["limits"] == {"notes": {"shown": 2, "total": 4, "truncated": False},
                              "ghosts": {"shown": 1, "total": 1}, "tags": {"shown": 2, "total": 2}}
    assert {"source": "n:hub.md", "target": "n:c.md", "kind": "link", "weight": 1} in part["edges"]
    assert {"source": "n:c.md", "target": "g:ghost", "kind": "link", "weight": 1} in part["edges"]
    assert all(e["target"] != "n:a.md" for e in part["edges"])  # a note not shown has no edge


def test_stats_count_the_notes_and_stop_at_the_limit(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    for name in ("a.md", "b.md", "sub/c.md", "d.txt"):
        write(root, name, "x")
    found = notes.stats(root)
    assert found["exists"] and found["count"] == 3 and found["newest"] and not found["truncated"]
    monkeypatch.setattr(notes, "MAX_NOTES", 2)
    assert notes.stats(root)["truncated"] and notes.read(tmp_path / "home", root)["truncated"]


def test_names_fold_as_holographic_folds_entity_names():
    assert notes.fold("Project-Lisbon") == notes.fold("  project   lisbon ") == "project lisbon"
    assert notes.fold("“Ana”") == "ana" and notes.fold("Семён") == notes.fold("семен")

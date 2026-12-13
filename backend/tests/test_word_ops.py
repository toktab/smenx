import pytest

from app.models import Recording, Transcript, Word
from app.services.word_ops import WordOpError, apply_operations, insert_timing, split_timing


def make(db, words):
    rec = Recording(public_id="r1", title="t", source="upload", storage_path="storage/audio/x.mp3",
                    mime_type="audio/mpeg", file_size_bytes=1, sha256="0" * 64, status="ready")
    db.add(rec); db.flush()
    tr = Transcript(recording_id=rec.id, version=1, model_id="scribe_v3", full_text="")
    db.add(tr); db.flush()
    ws = []
    for i, (t, s, e) in enumerate(words):
        w = Word(transcript_id=tr.id, position=(i + 1) * 1000, type="word", text=t, original_text=t, start_ms=s, end_ms=e)
        db.add(w); ws.append(w)
    db.flush()
    return tr, ws


def visible(db, tr):
    return [(w.text, w.start_ms, w.end_ms) for w in db.query(Word).filter_by(transcript_id=tr.id, is_deleted=False).order_by(Word.position)]


def test_split_timing_proportional():
    assert split_timing(0, 900, ["ab", "abcd"]) == [(0, 300), (300, 900)]
    assert split_timing(100, 100, ["a", "b"]) == [(100, 100), (100, 100)]


def test_insert_timing_gap_and_half():
    assert insert_timing((0, 500), (800, 1000)) == (500, 800)
    assert insert_timing((0, 500), (500, 1000)) == (250, 500)


def test_replace_keeps_timing(db):
    tr, ws = make(db, [("გამარჯობა", 100, 700), ("მსოფლიო", 800, 1400)])
    apply_operations(db, tr, [{"op": "replace", "word_id": ws[0].id, "text": "გაუმარჯოს"}])
    assert visible(db, tr)[0] == ("გაუმარჯოს", 100, 700)
    assert ws[0].is_edited and ws[0].original_text == "გამარჯობა"
    assert tr.edited_text == "გაუმარჯოს მსოფლიო"


def test_split_and_merge_roundtrip(db):
    tr, ws = make(db, [("abcdef", 0, 600), ("z", 700, 800)])
    res = apply_operations(db, tr, [{"op": "split", "word_id": ws[0].id, "texts": ["ab", "cdef"], "client_ids": ["tmp1"]}])
    assert visible(db, tr) == [("ab", 0, 200), ("cdef", 200, 600), ("z", 700, 800)]
    new_id = res.id_map["tmp1"]
    apply_operations(db, tr, [{"op": "merge", "word_ids": [ws[0].id, new_id], "text": "abcdef"}])
    assert visible(db, tr) == [("abcdef", 0, 600), ("z", 700, 800)]


def test_replace_with_space_splits(db):
    tr, ws = make(db, [("ab", 0, 400)])
    apply_operations(db, tr, [{"op": "replace", "word_id": ws[0].id, "text": "a b"}])
    assert visible(db, tr) == [("a", 0, 200), ("b", 200, 400)]


def test_insert_delete_restore_and_temp_ids(db):
    tr, ws = make(db, [("a", 0, 500), ("c", 900, 1200)])
    apply_operations(db, tr, [
        {"op": "insert", "after_word_id": ws[0].id, "text": "b", "client_id": "t1"},
        {"op": "replace", "word_id": "t1", "text": "B"},
    ])
    assert visible(db, tr) == [("a", 0, 500), ("B", 500, 900), ("c", 900, 1200)]
    apply_operations(db, tr, [{"op": "delete", "word_id": ws[1].id}])
    assert [v[0] for v in visible(db, tr)] == ["a", "B"]
    apply_operations(db, tr, [{"op": "restore", "word_id": ws[1].id}])
    assert [v[0] for v in visible(db, tr)] == ["a", "B", "c"]


def test_insert_renumbers_when_gap_runs_out(db):
    tr, ws = make(db, [("a", 0, 100), ("z", 100, 200)])
    for i in range(12):
        apply_operations(db, tr, [{"op": "insert", "after_word_id": ws[0].id, "text": f"w{i}"}])
    texts = [v[0] for v in visible(db, tr)]
    assert texts[0] == "a" and texts[-1] == "z" and len(texts) == 14
    assert texts[1:-1] == [f"w{i}" for i in reversed(range(12))]


def test_retime_validation(db):
    tr, ws = make(db, [("a", 0, 100)])
    with pytest.raises(WordOpError):
        apply_operations(db, tr, [{"op": "retime", "word_id": ws[0].id, "start_ms": 50, "end_ms": 10}])
    apply_operations(db, tr, [{"op": "retime", "word_id": ws[0].id, "start_ms": 10, "end_ms": 90}])
    assert visible(db, tr) == [("a", 10, 90)]

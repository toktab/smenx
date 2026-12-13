"""Word editing operations (APP_SPEC section 7). The server is the source of truth for timings."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Transcript, Word, WordEdit

POSITION_GAP = 1000
MAX_WORD_LEN = 255


class WordOpError(ValueError):
    pass


# ---------------------------------------------------------------- pure timing helpers


def split_timing(start_ms: int | None, end_ms: int | None, texts: list[str]) -> list[tuple[int | None, int | None]]:
    """Divide [start, end] between texts proportionally to their character length."""
    if start_ms is None or end_ms is None:
        return [(start_ms, end_ms) for _ in texts]
    total = sum(max(len(t), 1) for t in texts)
    span = max(end_ms - start_ms, 0)
    out: list[tuple[int, int]] = []
    cursor = start_ms
    acc = 0
    for i, t in enumerate(texts):
        acc += max(len(t), 1)
        end = end_ms if i == len(texts) - 1 else start_ms + round(span * acc / total)
        out.append((cursor, end))
        cursor = end
    return out


def insert_timing(prev: tuple[int | None, int | None] | None, nxt: tuple[int | None, int | None] | None) -> tuple[int | None, int | None]:
    """Gap between two words; if no gap, the second half of the previous word's time."""
    p_start, p_end = prev if prev else (None, None)
    n_start, _ = nxt if nxt else (None, None)
    if p_end is not None and n_start is not None and n_start > p_end:
        return p_end, n_start
    if p_start is not None and p_end is not None:
        mid = p_start + (p_end - p_start) // 2
        return mid, p_end
    if prev is None and n_start is not None:
        return max(n_start - 300, 0), n_start
    if p_end is not None:
        return p_end, p_end + 300
    return 0, 0


def clean_text(text: str) -> str:
    t = " ".join((text or "").split())
    if len(t) > MAX_WORD_LEN:
        raise WordOpError(f"Word is longer than {MAX_WORD_LEN} characters")
    return t


# ---------------------------------------------------------------- DB operations


@dataclass
class OpResult:
    affected: dict[int, Word] = field(default_factory=dict)
    id_map: dict[str, int] = field(default_factory=dict)  # client temp id -> real id


def _snap(w: Word) -> dict:
    return {"text": w.text, "start_ms": w.start_ms, "end_ms": w.end_ms, "is_deleted": bool(w.is_deleted)}


def _log(db: Session, tid: int, word_id: int | None, op: str, old, new):
    db.add(WordEdit(transcript_id=tid, word_id=word_id, operation=op, old_value=old, new_value=new))


def _get_word(db: Session, tid: int, word_id) -> Word:
    w = db.get(Word, int(word_id)) if word_id is not None else None
    if w is None or w.transcript_id != tid:
        raise WordOpError(f"Word {word_id} not found in this transcript")
    return w


def renumber(db: Session, tid: int) -> None:
    """Re-space all positions to 1000, 2000, ... (two passes to avoid unique clashes)."""
    db.flush()
    db.execute(update(Word).where(Word.transcript_id == tid).values(position=Word.position + 2_000_000_000))
    ids = db.scalars(select(Word.id).where(Word.transcript_id == tid).order_by(Word.position)).all()
    for i, wid in enumerate(ids, start=1):
        db.execute(update(Word).where(Word.id == wid).values(position=i * POSITION_GAP))
    db.expire_all()


def _free_positions(db: Session, tid: int, after_pos: int | None, count: int) -> list[int]:
    """Return `count` free positions strictly between after_pos and the next word; renumber if needed."""
    for attempt in range(2):
        lo = after_pos if after_pos is not None else 0
        nxt = db.scalar(
            select(Word.position).where(Word.transcript_id == tid, Word.position > lo).order_by(Word.position).limit(1)
        )
        hi = nxt if nxt is not None else lo + POSITION_GAP * (count + 1)
        step = (hi - lo) // (count + 1)
        if step >= 1:
            return [lo + step * (i + 1) for i in range(count)]
        if attempt == 0:
            # remember which word we were after, renumber, look it up again
            anchor_id = None
            if after_pos is not None:
                anchor_id = db.scalar(select(Word.id).where(Word.transcript_id == tid, Word.position == after_pos))
            renumber(db, tid)
            if anchor_id is not None:
                after_pos = db.get(Word, anchor_id).position
    raise WordOpError("Could not allocate word positions")


def _neighbours(db: Session, tid: int, pos: int) -> tuple[Word | None, Word | None]:
    base = select(Word).where(Word.transcript_id == tid, Word.is_deleted.is_(False), Word.type != "spacing")
    prev = db.scalar(base.where(Word.position <= pos).order_by(Word.position.desc()).limit(1))
    nxt = db.scalar(base.where(Word.position > pos).order_by(Word.position).limit(1))
    return prev, nxt


def op_replace(db: Session, tid: int, op: dict, res: OpResult) -> None:
    w = _get_word(db, tid, op.get("word_id"))
    text = clean_text(op.get("text", ""))
    if not text:
        return op_delete(db, tid, {"word_id": w.id}, res)
    if " " in text:
        return op_split(db, tid, {"word_id": w.id, "texts": text.split(" "), "client_ids": op.get("client_ids")}, res)
    old = _snap(w)
    w.text = text
    w.is_edited = w.original_text is None or text != w.original_text
    _log(db, tid, w.id, "replace", old, _snap(w))
    res.affected[w.id] = w


def op_split(db: Session, tid: int, op: dict, res: OpResult) -> None:
    w = _get_word(db, tid, op.get("word_id"))
    texts = [clean_text(t) for t in op.get("texts") or []]
    texts = [t for t in texts if t]
    if len(texts) < 1:
        raise WordOpError("split needs at least one text")
    if len(texts) == 1:
        return op_replace(db, tid, {"word_id": w.id, "text": texts[0]}, res)
    old = _snap(w)
    timings = split_timing(w.start_ms, w.end_ms, texts)
    positions = _free_positions(db, tid, w.position, len(texts) - 1)
    w = db.get(Word, w.id)  # may have been renumbered
    w.text = texts[0]
    w.start_ms, w.end_ms = timings[0]
    w.is_edited = True
    res.affected[w.id] = w
    client_ids = op.get("client_ids") or []
    new_words = []
    for i, (t, (s, e), p) in enumerate(zip(texts[1:], timings[1:], positions)):
        nw = Word(
            transcript_id=tid, position=p, type="word", text=t, original_text=None, start_ms=s, end_ms=e,
            speaker_id=w.speaker_id, logprob=None, is_edited=True, is_inserted=True, is_deleted=False,
        )
        db.add(nw)
        new_words.append(nw)
    db.flush()
    for i, nw in enumerate(new_words):
        res.affected[nw.id] = nw
        if i < len(client_ids) and client_ids[i] is not None:
            res.id_map[str(client_ids[i])] = nw.id
    _log(db, tid, w.id, "split", old, [_snap(w)] + [dict(_snap(n), id=n.id) for n in new_words])


def op_merge(db: Session, tid: int, op: dict, res: OpResult) -> None:
    ids = op.get("word_ids") or []
    if len(ids) < 2:
        raise WordOpError("merge needs at least two words")
    words = sorted((_get_word(db, tid, i) for i in ids), key=lambda x: x.position)
    first, last = words[0], words[-1]
    text = clean_text(op.get("text") or " ".join(x.text for x in words if not x.is_deleted))
    if " " in text:
        text = text.replace(" ", "")
    old = [dict(_snap(x), id=x.id) for x in words]
    starts = [x.start_ms for x in words if x.start_ms is not None]
    ends = [x.end_ms for x in words if x.end_ms is not None]
    first.text = text
    first.start_ms = first.start_ms if first.start_ms is not None else (min(starts) if starts else None)
    first.end_ms = last.end_ms if last.end_ms is not None else (max(ends) if ends else first.end_ms)
    first.is_edited = True
    first.is_deleted = False
    for x in words[1:]:
        x.is_deleted = True
        res.affected[x.id] = x
    res.affected[first.id] = first
    _log(db, tid, first.id, "merge", old, _snap(first))


def op_insert(db: Session, tid: int, op: dict, res: OpResult) -> None:
    text = clean_text(op.get("text", ""))
    if not text:
        raise WordOpError("insert needs text")
    after_id = op.get("after_word_id")
    after = _get_word(db, tid, after_id) if after_id is not None else None
    after_pos = after.position if after else None
    [pos] = _free_positions(db, tid, after_pos, 1)
    if after is not None:
        db.refresh(after)
    prev, nxt = _neighbours(db, tid, pos)
    s, e = op.get("start_ms"), op.get("end_ms")
    if s is None or e is None:
        s, e = insert_timing((prev.start_ms, prev.end_ms) if prev else None, (nxt.start_ms, nxt.end_ms) if nxt else None)
    if e < s:
        raise WordOpError("end_ms must be >= start_ms")
    speaker = (after.speaker_id if after else None) or (nxt.speaker_id if nxt else None)
    nw = Word(
        transcript_id=tid, position=pos, type="word", text=text, original_text=None, start_ms=s, end_ms=e,
        speaker_id=speaker, logprob=None, is_edited=True, is_inserted=True, is_deleted=False,
    )
    db.add(nw)
    db.flush()
    res.affected[nw.id] = nw
    if op.get("client_id") is not None:
        res.id_map[str(op["client_id"])] = nw.id
    _log(db, tid, nw.id, "insert", None, _snap(nw))


def op_delete(db: Session, tid: int, op: dict, res: OpResult) -> None:
    w = _get_word(db, tid, op.get("word_id"))
    old = _snap(w)
    w.is_deleted = True
    res.affected[w.id] = w
    _log(db, tid, w.id, "delete", old, _snap(w))


def op_restore(db: Session, tid: int, op: dict, res: OpResult) -> None:
    w = _get_word(db, tid, op.get("word_id"))
    old = _snap(w)
    w.is_deleted = False
    res.affected[w.id] = w
    _log(db, tid, w.id, "restore", old, _snap(w))


def op_retime(db: Session, tid: int, op: dict, res: OpResult) -> None:
    w = _get_word(db, tid, op.get("word_id"))
    s, e = op.get("start_ms"), op.get("end_ms")
    if s is None or e is None or int(s) < 0 or int(e) < int(s):
        raise WordOpError("retime needs 0 <= start_ms <= end_ms")
    old = _snap(w)
    w.start_ms, w.end_ms = int(s), int(e)
    if "text" in op and op["text"] is not None:
        t = clean_text(op["text"])
        if t:
            w.text = t
    w.is_edited = True
    res.affected[w.id] = w
    _log(db, tid, w.id, "retime", old, _snap(w))


OPS = {
    "replace": op_replace,
    "split": op_split,
    "merge": op_merge,
    "insert": op_insert,
    "delete": op_delete,
    "restore": op_restore,
    "retime": op_retime,
}


def rebuild_edited_text(db: Session, transcript: Transcript) -> str:
    rows = db.scalars(
        select(Word.text)
        .where(Word.transcript_id == transcript.id, Word.is_deleted.is_(False), Word.type != "spacing")
        .order_by(Word.position)
    ).all()
    transcript.edited_text = " ".join(rows)
    return transcript.edited_text


def apply_operations(db: Session, transcript: Transcript, operations: list[dict]) -> OpResult:
    """Apply a batch in one transaction. Ops may reference client temp ids created earlier in the batch."""
    res = OpResult()
    tid = transcript.id

    def resolve(v):
        if isinstance(v, str) and v in res.id_map:
            return res.id_map[v]
        return v

    for raw in operations:
        op = dict(raw)
        name = op.get("op")
        fn = OPS.get(name)
        if fn is None:
            raise WordOpError(f"Unknown operation '{name}'")
        for k in ("word_id", "after_word_id"):
            if k in op:
                op[k] = resolve(op[k])
        if "word_ids" in op:
            op["word_ids"] = [resolve(x) for x in op["word_ids"]]
        for k in ("word_id", "after_word_id"):
            if isinstance(op.get(k), str):
                try:
                    op[k] = int(op[k])
                except ValueError:
                    raise WordOpError(f"Unknown word id {op[k]}")
        fn(db, tid, op, res)
        db.flush()
    rebuild_edited_text(db, transcript)
    return res

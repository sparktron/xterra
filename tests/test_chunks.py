"""Task 11: chunks are built from post spans and keep the evidence a short reply carries."""
from xw.crawl import build_chunks, build_spans, is_guide_chunk, short_post_exclusion, store_thread
from xw.parse.base import Post

LONG = "Pulled the lower arm and replaced both bushings with the factory parts from the dealer. " * 3


def posts(*texts, authors=None):
    authors = authors or ["op"] + [f"u{i}" for i in range(1, len(texts))]
    return [Post(a, "2014-01-0%d" % (i % 9 + 1), t) for i, (a, t) in enumerate(zip(authors, texts))]


def test_short_replies_with_a_number_code_negation_or_outcome_are_kept():
    for text in ("80 ft-lb, not 60.", "Threw P0430 again.", "That did not fix it.", "Didn't work for me.",
                 "Fixed! Thanks all.", "Still leaking.", "Wrong, it's the other bolt."):
        assert short_post_exclusion(text) == "", text
    for text in ("thanks", "bump", "Subscribed", "Great write-up!", "+1"):
        assert short_post_exclusion(text), text


def test_excluded_posts_are_reported_with_their_reason():
    excluded: list = []
    chunks = build_chunks("T", posts(LONG, "thanks", "80 ft-lb on mine", "bump"), 14000, 100, 60, excluded=excluded)
    text = "\n".join(chunks)
    assert "80 ft-lb on mine" in text and "thanks" not in text.split("\n", 1)[1]
    assert [o for o, _ in excluded] == [2, 4] and all(r for _, r in excluded)


def test_a_short_tail_chunk_is_never_dropped():
    tail = "Turned out to be the 15A fuse."
    chunks = build_chunks("T", posts("word " * 300, "more words " * 120, tail), 1600, 400, 10)
    assert any(tail in c for c in chunks)
    # a short last group that does not fit into the previous chunk stays a chunk of its own
    chunks = build_chunks("T", posts("word " * 300, "x " * 700, tail), 1600, 400, 10)
    assert tail in chunks[-1]


def test_spans_name_their_posts_and_earlier_chunks_do_not_move_when_posts_are_added():
    ps = posts(*[f"Reply {i}: " + "the bolt was 17mm and seized. " * 12 for i in range(12)])
    spans = build_spans("T", ps, 1600, 100, 60)
    assert spans[0].first == 1 and spans[-1].last == 12
    assert all(a.last < b.first or a.last == b.first for a, b in zip(spans, spans[1:]))
    more = build_spans("T", ps + posts("New: " + "it was the 19mm. " * 10, authors=["late"]), 1600, 100, 60)
    assert [s.text for s in more[:len(spans) - 1]] == [s.text for s in spans[:-1]]


def test_split_guide_parts_are_ordered_and_the_opening_author_is_marked_in_replies():
    guide = "\n\n".join(f"Step {i}: remove bolt {i} with a 12mm socket and set it aside. " * 4 for i in range(1, 15))
    ps = posts(guide, "Which socket for the top bolt? " * 3, "A 12mm deep socket on the top bolt. " * 3,
               authors=["op", "bob", "op"])
    chunks = build_chunks("How-to: strut swap", ps, 2000, 100, 60, guide_first=True)
    guides = [c for c in chunks if is_guide_chunk(c)]
    assert len(guides) > 1
    parts = [line for c in guides for line in c.splitlines() if line.startswith("### Post 1")]
    assert parts == [f"### Post 1 by op (2014-01-01) (part {k} of {len(parts)})" for k in range(1, len(parts) + 1)]
    reply = next(c for c in chunks if "deep socket" in c)
    assert "### Post 3 by op (2014-01-03) (thread author)" in reply
    assert "### Post 2 by bob (2014-01-02)\n" in reply


def test_store_thread_records_spans_and_exclusions(cfg, conn):
    src = conn.execute("SELECT id FROM sources WHERE id='thenewx'").fetchone()[0]
    tid = conn.execute("INSERT INTO threads(source_id, url, title, status) VALUES(?,?,?, 'queued')",
                       (src, "https://www.thenewx.org/threads/t.5/", "T")).lastrowid
    store_thread(cfg, conn, tid, "T", posts(LONG, "thanks", "Same, 80 ft-lb."), 1)
    rows = conn.execute("SELECT first_post, last_post FROM chunks WHERE thread_id=?", (tid,)).fetchall()
    assert [tuple(r) for r in rows] == [(1, 3)]
    excl = conn.execute("SELECT ordinal, excluded FROM posts ORDER BY ordinal").fetchall()
    assert [(r[0], bool(r[1])) for r in excl] == [(1, False), (2, True), (3, False)]


def test_short_diagnostic_advice_and_outcomes_from_the_replay_are_kept():
    # paraphrased from the labelled 200-thread replay: short replies that carry a check, a cause or an outcome
    for text in ("Check the fusible links by the battery.", "I did the relearn and it's good now!",
                 "Probably a wheel bearing given that.", "Did you burp the cooling system?", "Swap complete",
                 "Blower resistor, I'd guess.", "Look at the u-joints.", "Main fuse box under the hood",
                 "It has continuity across it."):
        assert short_post_exclusion(text) == "", text


def test_an_extracted_thread_chunked_by_the_old_rules_is_adopted_not_revised(cfg, conn):
    """Re-reading the same posts is not a new source reading, even though today's chunker would keep a short reply the
    old one dropped; that reply waits for a deliberate re-extraction."""
    src = conn.execute("SELECT id FROM sources WHERE id='thenewx'").fetchone()[0]
    tid = conn.execute("INSERT INTO threads(source_id, url, title, status) VALUES(?,?,?, 'extracted')",
                       (src, "https://www.thenewx.org/threads/t.6/", "T")).lastrowid
    ps = posts(LONG, "Same, 80 ft-lb.")
    old = f"THREAD: T\n\n### Post 1 by op (2014-01-01)\n{LONG}"           # the old chunker dropped the short reply
    conn.execute("INSERT INTO chunks(thread_id, idx, text, status) VALUES(?,?,?, 'done')", (tid, 0, old))
    conn.commit()
    store_thread(cfg, conn, tid, "T", ps, 1)
    t = conn.execute("SELECT status, revision_id FROM threads WHERE id=?", (tid,)).fetchone()
    assert t["status"] == "extracted" and t["revision_id"]
    assert [tuple(r) for r in conn.execute("SELECT text, first_post, last_post FROM chunks WHERE thread_id=?", (tid,))] == [(old, 1, 1)]
    # a post whose words changed is a new reading
    store_thread(cfg, conn, tid, "T", posts(LONG + " Edited later.", "Same, 80 ft-lb."), 1)
    assert conn.execute("SELECT status FROM threads WHERE id=?", (tid,)).fetchone()[0] == "revised"

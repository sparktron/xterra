from xw import reconcile


def test_reconciliation_needs_whole_thread_and_matching_author(cfg, conn, tmp_path):
    base = "https://example.invalid/thread"
    thread = {"id": 1, "url": base, "pages_fetched": 1, "adapter": "xenforo", "source_id": "thenewx"}
    conn.execute("INSERT INTO threads(id,source_id,url) VALUES(1,'thenewx',?)", (base,))
    conn.execute("INSERT INTO chunks(thread_id,idx,text) VALUES(1,0,?)",
                 ("### Post 1 by Alice (2010-01-01)\nThe new gasket worked.",))
    cfg.cache_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.cache_dir / "thread.html"
    conn.execute("INSERT INTO fetches(url,source_id,path,status,fetched_at) VALUES(?,?,?,200,'2026')",
                 (base, "thenewx", str(path)))
    assert reconcile.audit_thread(cfg, conn, thread)["reason"] == "missing file"
    html = ('<article class="message--post" data-author="Alice">'
            '<time class="u-dt" datetime="2010-01-01"></time>'
            '<div class="bbWrapper">The new gasket worked.</div></article>')
    path.write_text(html)
    assert reconcile.audit_thread(cfg, conn, thread)["reason"] == "matching evidence"
    path.write_text(html.replace("Alice", "Bob"))
    assert reconcile.audit_thread(cfg, conn, thread)["reason"] == "different evidence"
    path.write_text(html + '<a class="pageNav-jump--next" href="/page2">Next</a>')
    assert reconcile.audit_thread(cfg, conn, thread)["reason"] == "incomplete pagination"
    assert conn.execute("select revision_id from threads where id=1").fetchone()[0] is None



def test_budget_resume_reuses_validated_pages(cfg, conn):
    import httpx
    from xw.crawl import harvest
    from xw.fetch import Fetcher

    cfg.crawl.as_dict().update(contact="test@example.invalid", max_fetches_primary=1,
                               max_fetches_per_source=1, respect_robots=False)
    source = conn.execute("SELECT * FROM sources WHERE id='thenewx'").fetchone()
    url = source["base_url"] + "/threads/one"
    conn.execute("INSERT INTO threads(source_id,url) VALUES('thenewx',?)", (url,))
    requests = []

    def response(request):
        requests.append(str(request.url))
        html = ('<article class="message--post" data-author="reader"><div class="bbWrapper">'
                + "The replacement gasket stopped the leak. " * 10 + '</div></article>')
        if str(request.url) == url:
            html += '<a class="pageNav-jump--next" href="/threads/two">Next</a>'
        return httpx.Response(200, text=html)

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        for expected in (0, 1):
            fetcher = Fetcher(cfg, conn, client=client, sleep=lambda _: None)
            assert harvest(cfg, conn, fetcher, source) == expected
    assert requests == [url, source["base_url"] + "/threads/two"]

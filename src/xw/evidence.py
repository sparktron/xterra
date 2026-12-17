"""One evidence selector for every stage (Task 12).

Extraction, verification, corrections, review, export, the job router and `qa`'s independent checks all ask
`select` which text backs a fact. A citation is one of:

* `absent`    the fact names no posts (every v1 fact): its evidence is the whole chunk.
* `cited`     every named post is in the chunk once (a post split into parts counts once): its evidence is
               those posts and nothing else.
* `invalid`   a named post is missing from the chunk or has no text.
* `ambiguous` a named number heads two different posts in the chunk, so the citation cannot say which.

Only `cited` evidence is attributed: an invalid or ambiguous citation falls back to the whole chunk for the
grounding and verifier checks (as before), but nothing published from it may say who wrote it or which posts it
rests on. A post header with no author ("### Post 3 (2012-01-01)") is a boundary like any other, and its author is
unknown; an unknown author never counts as an independent report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# What crawl.build_spans writes: "### Post 24 by name (2013-11-23)", then optionally " (thread author)" and
# " (part 2 of 3)". The author is optional (an anonymous post) and so is the date.
HEADER = re.compile(
    r"^### Post (?P<n>\d+)(?: by (?P<author>.*?))?(?: \((?P<date>\d{4}-\d\d-\d\d)\))?(?P<opener> \(thread author\))?"
    r"(?: \(part (?P<part>\d+) of (?P<parts>\d+)\))?[ \t]*$", re.M)
# Any line that starts like a header, so a header this module cannot parse still ends the post before it.
_ANY = re.compile(r"^### Post \d+\b[^\n]*$", re.M)

ABSENT, CITED, INVALID, AMBIGUOUS = "absent", "cited", "invalid", "ambiguous"


@dataclass(frozen=True)
class Post:
    number: int
    author: str        # "" when the header names nobody
    header: str
    body: str
    part: int          # 0 for a whole post


@dataclass(frozen=True)
class Evidence:
    status: str
    posts: tuple[int, ...]           # the citation as the fact gives it
    source: str                      # text the deterministic checks use (cited bodies, or the whole chunk)
    labelled: str                    # the same evidence with its post headers, for a verifier or reviewer
    authors: tuple[str, ...] = ()    # every known author of the posts the evidence covers
    author: str = ""                 # the one known author behind the evidence, "" when unknown or several
    why: str = ""
    selected: tuple[Post, ...] = field(default=(), repr=False)

    @property
    def attributed(self) -> bool:
        """True when the evidence is the cited posts and nothing else (who said it is known from the chunk)."""
        return self.status == CITED


def split_posts(text: str) -> list[Post]:
    """The chunk's posts in order. A line that looks like a header but does not parse still starts a new post
    (author unknown), so no post's text runs into another's."""
    heads = list(_ANY.finditer(text))
    out = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        m = HEADER.fullmatch(h[0])
        number = int(m["n"]) if m else int(re.match(r"### Post (\d+)", h[0])[1])
        author = (m["author"] or "").strip() if m else ""
        out.append(Post(number, author, h[0], text[h.end():end].strip(), int(m["part"] or 0) if m else 0))
    return out


def _known(post: Post, thread_author: str) -> str:
    # An anonymous header on post 1 is the thread's opening post, whose author the thread records.
    return post.author or (thread_author.strip() if post.number == 1 else "")


def _author(posts: list[Post], thread_author: str, has_headers: bool) -> tuple[tuple[str, ...], str]:
    if not has_headers:     # a manual page or a saved note without post headers: the document's author
        a = thread_author.strip()
        return ((a,) if a else ()), a
    names = [_known(p, thread_author) for p in posts]
    known = tuple(sorted({n for n in names if n}, key=str.lower))
    one = {n.lower() for n in names}
    return known, (known[0] if len(one) == 1 and all(names) else "")


def select(text: str, posts: list[int] | tuple[int, ...] | None, thread_author: str = "") -> Evidence:
    """The evidence behind a fact that cites `posts` of chunk `text`."""
    cited = tuple(posts or ())
    all_posts = split_posts(text)
    if not cited:
        known, one = _author(all_posts, thread_author, bool(all_posts))
        return Evidence(ABSENT, cited, text, text, known, one, "the fact names no posts", tuple(all_posts))
    by_number: dict[int, list[Post]] = {}
    for p in all_posts:
        by_number.setdefault(p.number, []).append(p)
    wanted = sorted(set(cited))
    for n in wanted:
        group = by_number.get(n, [])
        if not group:
            return _fallback(INVALID, cited, text, all_posts, thread_author, f"post {n} is not in the chunk")
        if len({p.author.lower() for p in group}) > 1 or (len(group) > 1 and not all(p.part for p in group)) \
                or len({p.part for p in group}) < len(group):
            return _fallback(AMBIGUOUS, cited, text, all_posts, thread_author, f"post {n} appears more than once")
        if not any(p.body for p in group):
            return _fallback(INVALID, cited, text, all_posts, thread_author, f"post {n} has no text")
    chosen = [p for p in all_posts if p.number in set(wanted) and p.body]
    known, one = _author(chosen, thread_author, True)
    return Evidence(CITED, cited, "\n\n".join(p.body for p in chosen),
                    "\n\n".join(f"{p.header}\n{p.body}" for p in chosen), known, one, "", tuple(chosen))


def _fallback(status: str, cited: tuple[int, ...], text: str, all_posts: list[Post], thread_author: str, why: str) -> Evidence:
    # The checks still need text to run against, so the whole chunk stands in; the author is not known.
    known, _ = _author(all_posts, thread_author, bool(all_posts))
    return Evidence(status, cited, text, text, known, "", why, tuple(all_posts))

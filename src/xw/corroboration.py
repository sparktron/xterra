"""Conservative grouping and counting of independent community evidence."""
from collections import defaultdict


def application(fact) -> tuple:
    """Only identical stated limits can corroborate the whole application."""
    fields = (fact.years, fact.year_ranges, fact.engines, fact.drivetrain, fact.trims, fact.conditions)
    return tuple(tuple(sorted({" ".join(str(v).casefold().split()) for v in values})) for values in fields)


def independent(reports) -> int:
    """Maximum matching of authors to distinct threads. Anonymous reports add no edges."""
    authors = defaultdict(set)
    for thread, author in reports:
        if author.strip():
            authors[thread].add(author.strip().casefold())
    assigned = {}

    def match(thread, seen):
        for author in authors[thread]:
            if author in seen:
                continue
            seen.add(author)
            if author not in assigned or match(assigned[author], seen):
                assigned[author] = thread
                return True
        return False

    return sum(match(thread, set()) for thread in authors)


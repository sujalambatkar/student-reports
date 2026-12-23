"""Shared paging helpers.

Two styles are used:
* Table lists (students, reports) return an envelope {items, total, page, pages} and take page/limit.
* Plain lists (dropdown data: orgs, labs, schools, subjects, batches, users) keep returning a JSON array,
  but are hard-capped (limit/offset) and report the full size in the X-Total-Count header, so a huge
  table can never be dumped in one response and a truncated result can be detected.
"""
from fastapi import Query, Response

PAGE_SIZE_MAX = 200      # table endpoints
LIST_LIMIT_MAX = 1000    # plain list endpoints


def pages_for(total: int, limit: int) -> int:
    return max(1, (total + limit - 1) // limit)


def list_params(default: int = LIST_LIMIT_MAX, maximum: int = LIST_LIMIT_MAX):
    """Dependency-free pair of Query defaults for plain lists: use as `limit: int = LIMIT, offset: int = OFFSET`."""
    return Query(default, ge=1, le=maximum), Query(0, ge=0)


LIMIT, OFFSET = list_params()


def capped(query, response: Response, limit: int, offset: int):
    """Run `query` (already ordered) with limit/offset and expose the total in X-Total-Count."""
    response.headers["X-Total-Count"] = str(query.count())
    return query.offset(offset).limit(limit).all()


def capped_list(items: list, response: Response, limit: int, offset: int):
    """Same for a Python list (used where scope filtering happens in Python)."""
    response.headers["X-Total-Count"] = str(len(items))
    return items[offset:offset + limit]

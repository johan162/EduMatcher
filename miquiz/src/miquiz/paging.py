"""Paging for long lists (the student list is 50 per page, design §10.1)."""

from __future__ import annotations

from dataclasses import dataclass

PAGE_SIZE = 50


@dataclass(frozen=True)
class Page:
    total: int
    page: int  # 1-based, already clamped into range
    pages: int
    size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size

    @property
    def limit(self) -> int:
        return self.size

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def first_item(self) -> int:
        return 0 if self.total == 0 else self.offset + 1

    @property
    def last_item(self) -> int:
        return min(self.total, self.offset + self.size)


def paginate(total: int, page: int, size: int = PAGE_SIZE) -> Page:
    """A page request clamped to what exists: a stale or hand-made page number
    shows the nearest real page instead of an error or an empty list."""
    pages = max(1, -(-total // size))
    return Page(total=total, page=min(max(page, 1), pages), pages=pages, size=size)

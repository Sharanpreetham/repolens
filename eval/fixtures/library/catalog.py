def normalize_isbn(isbn: str) -> str:
    """Remove formatting from a book identifier."""
    return isbn.replace("-", "").replace(" ", "")


def find_title(records: list[dict], isbn: str) -> dict | None:
    """Find the catalog entry by normalized ISBN."""
    key = normalize_isbn(isbn)
    return next((record for record in records if normalize_isbn(record["isbn"]) == key), None)


def sorted_shelf(records: list[dict]) -> list[dict]:
    return sorted(records, key=lambda book: (book["author"].casefold(), book["title"].casefold()))


class ReadingList:
    def __init__(self):
        self.titles = []

    def add(self, title: str) -> None:
        if title not in self.titles:
            self.titles.append(title)


class WaitList:
    def __init__(self):
        self.patrons = []

    def add(self, patron: int) -> None:
        self.patrons.append(patron)

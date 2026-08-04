"""In-memory persistence for synthetic widgets."""


class WidgetRepository:
    """Store widget names without external side effects."""

    def __init__(self) -> None:
        self._names: list[str] = []

    def add(self, name: str) -> None:
        self._names.append(name)

    def list_names(self) -> list[str]:
        return list(self._names)

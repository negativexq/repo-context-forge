"""Application service for synthetic widgets."""

from pydantic import BaseModel, Field

from demo_app.repository import WidgetRepository


class Widget(BaseModel):
    """Validated widget returned by the demo service."""

    name: str = Field(min_length=1)


class WidgetService:
    """Coordinate widget validation and storage."""

    def __init__(self, repository: WidgetRepository) -> None:
        self._repository = repository

    def create(self, name: str) -> Widget:
        widget = Widget(name=name)
        self._repository.add(widget.name)
        return widget

    def list_widgets(self) -> list[Widget]:
        return [Widget(name=name) for name in self._repository.list_names()]

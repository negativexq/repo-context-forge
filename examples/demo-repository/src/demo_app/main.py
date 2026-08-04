"""Console entry point for the synthetic demo application."""

from demo_app.repository import WidgetRepository
from demo_app.service import WidgetService


def build_service() -> WidgetService:
    """Construct the demo service and its in-memory repository."""
    return WidgetService(WidgetRepository())


def main() -> None:
    """Create one widget and print its validated name."""
    widget = build_service().create("example-widget")
    print(widget.name)


if __name__ == "__main__":
    main()

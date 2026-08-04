from demo_app.repository import WidgetRepository
from demo_app.service import WidgetService


def test_create_and_list_widgets() -> None:
    service = WidgetService(WidgetRepository())
    created = service.create("sample")
    assert created.name == "sample"
    assert [widget.name for widget in service.list_widgets()] == ["sample"]

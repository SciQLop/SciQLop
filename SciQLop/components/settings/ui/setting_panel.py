import shiboken6
from PySide6.QtCore import Slot, QModelIndex, Qt, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QListView, QLineEdit,
    QHBoxLayout, QSplitter, QScrollArea, QSpacerItem, QSizePolicy, QFrame,
    QStackedWidget, QPushButton, QCheckBox,
)
from PySide6.QtGui import QFont, QPalette, QShowEvent
from pydantic import ValidationError
from SciQLop.components.settings import SettingsCategory, ConfigEntry
from SciQLop.components.settings.backend import SciQLopConfigEntry
from SciQLop.components.settings.backend.entry import is_advanced, validated_value, SETTINGS
from SciQLop.components.sciqlop_logging import getLogger
from ..backend.model import SettingsFilterProxyModel
from .settings_delegates import get_delegate_for_field, is_field_editable
from SciQLop.core.ui import HLine, increase_font_size, Metrics

log = getLogger(__name__)


class SettingsCategories(QListView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsCategories")
        self.setModel(SettingsFilterProxyModel(self))
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)

    @Slot(str)
    def filter(self, text: str):
        model = self.model()
        if isinstance(model, SettingsFilterProxyModel):
            model.setFilterFixedString(text)


class SettingsLeftPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsLeftPanel")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(8, 8, 0, 8)
        self.layout.setSpacing(6)

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter settings...")
        self.filter.setClearButtonEnabled(True)

        self.layout.addWidget(self.filter)
        self.categories_list = SettingsCategories()
        self.layout.addWidget(self.categories_list)
        self.filter.textChanged.connect(self.categories_list.filter)

        self.show_advanced = QCheckBox("Show advanced settings")
        self.show_advanced.setToolTip(
            "Also list expert settings: diagnostics, tuning knobs and "
            "rarely needed options.")
        self.layout.addWidget(self.show_advanced)


def _restart_mode(field_info):
    """``json_schema_extra["restart_required"]``: True (any change) or
    "on_removal" (only removing or disabling something), else None."""
    extra = field_info.json_schema_extra
    return extra.get("restart_required") if isinstance(extra, dict) else None


def _enabled_names(value) -> set:
    if isinstance(value, dict):
        return {k for k, v in value.items() if getattr(v, "enabled", True)}
    return set(value or [])


def needs_restart(mode, old, new) -> bool:
    if mode == "on_removal":
        return bool(_enabled_names(old) - _enabled_names(new))
    return bool(mode)


class RestartNotice(QFrame):
    """Shown under a setting whose change only takes effect after a restart."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RestartNotice")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Restart SciQLop to apply this change."))
        layout.addStretch(1)
        self.button = QPushButton("Restart now")
        self.button.clicked.connect(self._restart)
        layout.addWidget(self.button)

    @staticmethod
    def _restart():
        from SciQLop.sciqlop_app import restart_sciqlop
        restart_sciqlop()


def _refusal_reason(error: Exception) -> str:
    if not isinstance(error, ValidationError):
        return f"This value could not be saved: {error}"
    return error.errors()[0]["msg"].removeprefix("Value error, ")


class SettingRow(QFrame):
    def __init__(self, field_name: str, field_info, instance, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingRow")
        self._field_name = field_name
        self._instance = instance

        self._delegate = get_delegate_for_field(field_name, field_info)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*Metrics.margins(1.5, 0.8, 1.5, 0.8))
        layout.setSpacing(Metrics.spacing(0.4))

        name_label = QLabel(field_name.replace('_', ' ').title())
        font = name_label.font()
        font.setWeight(QFont.Weight.Medium)
        name_label.setFont(font)
        layout.addWidget(name_label)

        if field_info.description:
            desc_label = QLabel(field_info.description)
            desc_label.setObjectName("SettingDescription")
            desc_font = desc_label.font()
            desc_font.setPointSizeF(desc_font.pointSizeF() * 0.85)
            desc_label.setFont(desc_font)
            desc_label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            desc_label.setWordWrap(True)
            layout.addWidget(desc_label)

        layout.addWidget(self._delegate)

        self._restart_mode = _restart_mode(field_info)
        self.restart_notice = RestartNotice() if self._restart_mode else None
        if self.restart_notice is not None:
            self.restart_notice.hide()
            layout.addWidget(self.restart_notice)

        self.error_label = QLabel()
        self.error_label.setObjectName("SettingError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        current_value = getattr(instance, field_name)
        self._delegate.set_value(current_value)
        self._delegate.value_changed.connect(self._on_value_changed)

    @property
    def field_name(self) -> str:
        return self._field_name

    @Slot(object)
    def _on_value_changed(self, value):
        try:
            old = getattr(self._instance, self._field_name)
            value = validated_value(self._instance, self._field_name, value)
            setattr(self._instance, self._field_name, value)
            self._instance.save()
            self.error_label.hide()
            if self.restart_notice is not None and needs_restart(self._restart_mode, old, value):
                self.restart_notice.show()
        except Exception as e:
            log.error(f"Failed to save setting {self._field_name}: {e}")
            self.error_label.setText(_refusal_reason(e))
            self.error_label.show()
            current = getattr(self._instance, self._field_name)
            self._delegate.set_value(current)


class SectionHeader(QWidget):
    """A section header with title and separator line."""
    def __init__(self, title: str, level: int = 0, parent=None):
        super().__init__(parent)
        self.setObjectName("SectionHeader")
        self.title = title
        layout = QVBoxLayout(self)
        indent = Metrics.em(1.5 + level * 1.5)
        layout.setContentsMargins(indent, Metrics.em(1.5), Metrics.em(1.5), Metrics.spacing())
        layout.setSpacing(Metrics.spacing(0.4))

        lbl = QLabel(title.title())
        lbl.setObjectName("SectionTitle")
        font = lbl.font()
        font.setBold(True)
        if level == 0:
            font.setPointSizeF(font.pointSizeF() * 1.15)
        lbl.setFont(font)
        layout.addWidget(lbl)
        layout.addWidget(HLine())


def _entry_widgets(entry_cls: type[ConfigEntry], instance: ConfigEntry,
                   show_advanced: bool, level: int = 0) -> list[QWidget]:
    """SettingRow widgets for the entry's shown fields, nesting child
    ConfigEntry fields as sub-sections (omitted when they show nothing)."""
    widgets: list[QWidget] = []
    for field_name, field_info in entry_cls.model_fields.items():
        annotation = field_info.annotation
        if isinstance(annotation, type) and issubclass(annotation, ConfigEntry):
            nested = _entry_widgets(annotation, getattr(instance, field_name),
                                    show_advanced, level + 1)
            if nested:
                widgets.append(SectionHeader(field_name.replace('_', ' '), level=level + 1))
                widgets.extend(nested)
        elif is_field_editable(field_name, field_info) and (
                show_advanced or not is_advanced(entry_cls, field_info)):
            widgets.append(_indented(SettingRow(field_name, field_info, instance), level))
    return widgets


def _indented(row: QWidget, level: int) -> QWidget:
    if level > 0:
        indent = Metrics.em(1.5 + level * 1.5)
        row.layout().setContentsMargins(indent, Metrics.spacing(), Metrics.em(1.5), Metrics.spacing())
    return row


class CategoryView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsCategoryView")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = QLabel()
        self._header.setObjectName("SettingsCategoryHeader")
        self._header.setContentsMargins(*Metrics.margins(1.5, 1.2, 1.5, 1.2))
        increase_font_size(self._header, 1.4)
        font = self._header.font()
        font.setBold(True)
        self._header.setFont(font)
        layout.addWidget(self._header)
        layout.addWidget(HLine())

        self._stack = QStackedWidget()
        layout.addWidget(self._stack)

        self._page_cache: dict[str, int] = {}
        self._show_advanced = False
        self._current: str | None = None

    def set_show_advanced(self, show: bool):
        self._show_advanced = show
        self.clear_cache()
        if self._current is not None:
            self.show_category(self._current)

    def clear_cache(self):
        """Remove all cached pages so they are rebuilt on next selection."""
        while self._stack.count():
            w = self._stack.widget(0)
            self._stack.removeWidget(w)
            w.deleteLater()
        self._page_cache.clear()

    def show_category(self, category_name: str):
        self._current = category_name
        self._header.setText(category_name.title())

        if category_name in self._page_cache:
            self._stack.setCurrentIndex(self._page_cache[category_name])
            return

        page = self._build_category_page(category_name)
        idx = self._stack.addWidget(page)
        self._page_cache[category_name] = idx
        self._stack.setCurrentIndex(idx)

    def scroll_to(self, section: str):
        page = self._stack.currentWidget()
        for header in page.findChildren(SectionHeader):
            if header.title == section:
                page.verticalScrollBar().setValue(header.y())

    def _build_category_page(self, category_name: str) -> QWidget:
        entries = [
            cls for cls in ConfigEntry.list_entries().values()
            if cls.category == category_name
        ]

        subcategory_groups: dict[str, list] = {}
        for entry_cls in entries:
            subcategory_groups.setdefault(entry_cls.subcategory, []).append(entry_cls)
        sorted_groups = sorted(subcategory_groups.items())
        multiple_subcategories = len(sorted_groups) > 1

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(*Metrics.margins(1, 0.5, 1, 1))
        inner_layout.setSpacing(Metrics.spacing())

        for subcategory, entry_classes in sorted_groups:
            widgets = [w for entry_cls in entry_classes
                       for w in _entry_widgets(entry_cls, entry_cls(), self._show_advanced)]
            if widgets and multiple_subcategories:
                inner_layout.addWidget(SectionHeader(subcategory, level=0))
            for widget in widgets:
                inner_layout.addWidget(widget)

        inner_layout.addSpacerItem(
            QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        )
        scroll.setWidget(inner)
        return scroll


class SettingsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsPanel")
        self._initialized = False
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.setHandleWidth(1)
        self._splitter.setContentsMargins(0, 0, 0, 0)

        self._left_panel = SettingsLeftPanel()
        self._splitter.addWidget(self._left_panel)

        self._category_view = CategoryView()
        self._splitter.addWidget(self._category_view)

        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._splitter)

        # Wire up selection
        sel = self._left_panel.categories_list.selectionModel()
        sel.currentChanged.connect(self._on_category_changed)

        self.show_advanced = self._left_panel.show_advanced
        self.show_advanced.setChecked(SciQLopConfigEntry().show_advanced_settings)
        self._apply_show_advanced(self.show_advanced.isChecked())
        self.show_advanced.toggled.connect(self._on_show_advanced_toggled)

        SETTINGS.signals.added.connect(self._on_settings_changed)
        SETTINGS.signals.removed.connect(self._on_settings_changed)

    def sizeHint(self):
        return Metrics.size(55, 35)

    def showEvent(self, event: QShowEvent):
        super().showEvent(event)
        if not self._initialized:
            self._initialize()

    def _initialize(self):
        self._initialized = True
        self._refresh()

    def show_category(self, category: str, section: str):
        """Select *category* and bring its *section* into view, whatever was filtered or selected."""
        if not self._initialized:
            self._initialize()
        self._left_panel.filter.clear()
        categories = self._left_panel.categories_list
        categories.setCurrentIndex(categories.model().index(self._row_of(category), 0))
        # Once laid out: a page just built has no positions yet
        QTimer.singleShot(0, self._category_view, lambda: self._category_view.scroll_to(section))

    def _refresh(self, keep: str | None = None):
        """Rebuild the model from current ConfigEntry registry and select ``keep``, else the first item."""
        proxy = self._left_panel.categories_list.model()
        if isinstance(proxy, SettingsFilterProxyModel):
            proxy.rebuild()
        self._category_view.clear_cache()
        model = self._left_panel.categories_list.model()
        if model.rowCount(QModelIndex()) > 0:
            self._left_panel.categories_list.setCurrentIndex(
                model.index(self._row_of(keep), 0, QModelIndex())
            )

    @Slot(object)
    def _on_settings_changed(self, _entry_cls):
        if shiboken6.isValid(self) and self._initialized:
            self._refresh(keep=self._category_view._current)

    def _row_of(self, category: str | None) -> int:
        model = self._left_panel.categories_list.model()
        names = [model.index(r, 0).data() for r in range(model.rowCount())]
        return names.index(category) if category in names else 0

    def _apply_show_advanced(self, show: bool):
        proxy = self._left_panel.categories_list.model()
        if isinstance(proxy, SettingsFilterProxyModel):
            proxy.set_show_advanced(show)
        self._category_view.set_show_advanced(show)

    @Slot(bool)
    def _on_show_advanced_toggled(self, show: bool):
        with SciQLopConfigEntry() as settings:
            settings.show_advanced_settings = show
        self._apply_show_advanced(show)
        self._select_first_category_if_none()

    def _select_first_category_if_none(self):
        categories = self._left_panel.categories_list
        if not categories.currentIndex().isValid() and categories.model().rowCount() > 0:
            categories.setCurrentIndex(categories.model().index(0, 0))

    @Slot(QModelIndex, QModelIndex)
    def _on_category_changed(self, current: QModelIndex, _previous: QModelIndex):
        name = current.data(Qt.ItemDataRole.DisplayRole)
        if name:
            self._category_view.show_category(name)

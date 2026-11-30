"""Keyboard and UIA access of plain widgets: read-only values (E-27), tool buttons (E-31)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from lianiq.ui.workspaces.settings import read_only_value


def test_text_is_mirrored_into_the_accessible_description() -> None:
    QApplication.instance() or QApplication([])
    value = read_only_value("Readiness")

    value.setText("Voice German: Ready")

    assert value.accessibleName() == "Readiness"
    assert value.accessibleDescription() == "Voice German: Ready"


def test_enter_activates_a_voice_row_tool_button() -> None:
    """E-31: Enter/Return clicks a focused tool button like Space does."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from lianiq.ui.voice_output_rows import ToolButton

    QApplication.instance() or QApplication([])
    button = ToolButton()
    clicks: list[bool] = []
    button.clicked.connect(lambda: clicks.append(True))

    QTest.keyClick(button, Qt.Key.Key_Return)
    QTest.keyClick(button, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    QTest.keyClick(button, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)

    assert clicks == [True, True]

from __future__ import annotations

from raw_editor.domain.models import EditSettings


class EditHistory:
    def __init__(self, initial: EditSettings | None = None) -> None:
        self._undo_stack: list[EditSettings] = []
        self._redo_stack: list[EditSettings] = []
        self.current = initial or EditSettings()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def commit(self, settings: EditSettings) -> None:
        if settings == self.current:
            return

        self._undo_stack.append(self.current)
        self.current = settings
        self._redo_stack.clear()

    def replace_current(self, settings: EditSettings) -> None:
        self.current = settings

    def undo(self) -> EditSettings:
        if not self._undo_stack:
            return self.current

        self._redo_stack.append(self.current)
        self.current = self._undo_stack.pop()
        return self.current

    def redo(self) -> EditSettings:
        if not self._redo_stack:
            return self.current

        self._undo_stack.append(self.current)
        self.current = self._redo_stack.pop()
        return self.current

"""Errors a user can act on. Every one has a stable code, a plain message and a next step."""


class ConversionError(Exception):
    def __init__(self, status: int, code: str, message: str, action: str):
        super().__init__(message)
        self.status, self.code, self.message, self.action = status, code, message, action

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "action": self.action}}

class ToolError(Exception):
    """An expected tool failure the model may hear about: a short code and a safe message.

    Handlers raise it for "not found", "the database is not responding", "the shipping service rejected our key".
    registry.execute() turns it into {"ok": false, "error": code, "message": message}. Never put upstream response
    bodies, URLs, keys or stack traces into the message.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message

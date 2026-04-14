class PaigeError(Exception):
    """Base exception for pAIge domain errors."""


class SchemaGenerationError(PaigeError):
    """Raised when the LLM fails to produce a valid DocumentManifest after all retries."""

    def __init__(self, message: str, attempt: int = 0):
        super().__init__(message)
        self.attempt = attempt

class PaigeError(Exception):
    """Base exception for all Paige application errors."""
    pass

class SchemaGenerationError(PaigeError):
    """Raised when LLM schema generation or Pydantic validation fails after maximum retries."""
    def __init__(self, message: str, attempt: int = 0):
        super().__init__(message)
        self.attempt = attempt

class TemplateError(PaigeError):
    """Raised when ReportLab layout construction fails to build from the manifest."""
    pass

class BuildError(PaigeError):
    """Raised when PDF rendering to bytes fails."""
    pass

class RenderError(PaigeError):
    """Raised when Augraphy or image conversion fails."""
    pass

"""Public service errors shared by the web and command-line entry points."""


class ServiceError(Exception):
    def __init__(self, code, message, status=503):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class EmbeddingUnavailable(ServiceError):
    def __init__(self):
        super().__init__("embedding_unavailable", "Text search is temporarily unavailable. Exact verse lookup is still available.")


class GenerationUnavailable(ServiceError):
    def __init__(self):
        super().__init__("generation_unavailable", "Answer generation is temporarily unavailable. You can read the retrieved passages below.")


class IndexUnavailable(ServiceError):
    def __init__(self):
        super().__init__("index_unavailable", "The text index is unavailable. Please try again after the index has been restored.")

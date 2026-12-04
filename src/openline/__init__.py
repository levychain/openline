"""openline: free phone line-type checker (mobile, landline, VoIP) for people and AI agents."""

from .checker import TYPES, Checker, LineResult, check, check_many

__version__ = "0.1.0"
__all__ = ["Checker", "LineResult", "TYPES", "check", "check_many", "__version__"]

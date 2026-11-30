"""A small Reddit text-posting interface with durable submission receipts."""

from .poster import PosterError, login, post_text, preview_text

__all__ = ["PosterError", "login", "post_text", "preview_text"]

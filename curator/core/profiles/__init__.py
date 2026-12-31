"""The profiles Curator knows. A new kind of data gets its own module here and one line in PROFILES."""

from .base import Found, Profile, Recording, Subject
from .olfactometer import Olfactometer

PROFILES: list[Profile] = [Olfactometer()]

__all__ = ["Found", "Profile", "Recording", "Subject", "PROFILES"]

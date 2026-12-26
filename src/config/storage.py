from pathlib import Path

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class VersionedStaticFilesStorage(StaticFilesStorage):
    """Adds the time of the last change to each address, so a browser fetches a changed file.

    Without it a browser may keep using an old stylesheet: the development server does not
    say how long a file stays valid.
    """

    def url(self, name: str | None) -> str:
        url = super().url(name)
        path = finders.find(name) if name else None
        if not isinstance(path, str):
            return url
        return f"{url}?v={Path(path).stat().st_mtime_ns:x}"

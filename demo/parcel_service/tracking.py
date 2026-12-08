class Parcel:
    def __init__(self, label: str):
        self.label = label
        self.events = []

    def record_scan(self, location: str) -> None:
        """Record a scan for the current parcel."""
        self.events.append(location)

    def current_location(self) -> str | None:
        return self.events[-1] if self.events else None


class Depot:
    def __init__(self):
        self.scans = 0

    def record_scan(self, location: str) -> None:
        """Count scans accepted by this depot."""
        self.scans += 1

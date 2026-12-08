class PodcastRoom:
    def __init__(self):
        self.mic_count = 4

    def capacity(self):
        """Each speaker needs a microphone."""
        return self.mic_count


class RehearsalRoom:
    def __init__(self):
        self.floor_area = 30

    def capacity(self):
        """Budget three square meters per musician."""
        return self.floor_area // 3


def select_room(rooms, group_size):
    return next((room for room in rooms if room.capacity() >= group_size), None)

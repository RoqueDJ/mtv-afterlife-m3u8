
import random

SONG_TITLES = {
    "song1": "Eiffel 65 – Blue (Da Ba Dee)",
    "song2": "Eiffel 65 – Move Your Body",
    "song3": "Eiffel 65 – Too Much of Heaven",
    "song4": "Scatman John – Scatman",
    "song5": "Aqua – Barbie Girl",
    "song6": "Aqua – Doctor Jones",
    "song7": "Aqua – Turn Back Time",
    "song8": "Ace of Base – All That She Wants",
    "song9": "Ace of Base – The Sign",
    "song10": "Ace of Base – Don't Turn Around",
    "song11": "Corona – The Rhythm of the Night",
    "song12": "Scatman John – Scatman's World",
    "song13": "Sash! – Encore Une Fois",
    "song14": "Real McCoy – Another Night",
    "song15": "Real McCoy – Run Away",
    "song16": "Snap! – Rhythm Is a Dancer",
    "song17": "Snap! – The Power",
    "song18": "2 Unlimited – No Limit",
    "song19": "Dr. Alban – It's My Life",
    "song20": "ATC – Around the World",
    "song21": "Vengaboys – Boom, Boom, Boom, Boom!",
    "song22": "Technotronic – Pump Up the Jam",
    "song23": "Culture Beat – Mr. Vain",
    "song24": "Haddaway – What Is Love",
    "song25": "Robert Miles – Children"
}

SONGS = [
    {
        "id": key,
        "kind": "song",
        "title": title,
        "url": (
            "https://ia600600.us.archive.org/1/items/"
            f"mtv-afterlife-songs/{key}.mp4"
        )
    }
    for key, title in SONG_TITLES.items()
]

ADS = [
    "https://ia803201.us.archive.org/23/items/mtv-afterlife-90s-ads/ad1.mp4",
    "https://ia803201.us.archive.org/23/items/mtv-afterlife-90s-ads/ad2.mp4",
    "https://ia803201.us.archive.org/23/items/mtv-afterlife-90s-ads/ad3.mp4",
    "https://ia803201.us.archive.org/23/items/mtv-afterlife-90s-ads/ad4.mp4"
]

BUMPERS = [
    "https://ia600100.us.archive.org/7/items/mtv-afterlife-90s-bumpers/bumper1.mp4"
]


def make_cycle(previous_last_song=None):
    songs = SONGS.copy()
    random.shuffle(songs)

    # Prevent the last song of the previous cycle
    # from being the first song of this cycle.
    if (
        previous_last_song is not None
        and songs[0]["id"] == previous_last_song
    ):
        songs[0], songs[1] = songs[1], songs[0]

    schedule = []

    for position, song in enumerate(songs, start=1):
        schedule.append(song)

        # Original MTV Afterlife programming pattern:
        # Song 1, Song 2, Ad, Song 3, Bumper.

        if position % 3 == 2:
            schedule.append({
                "kind": "ad",
                "title": "Advertisement",
                "url": random.choice(ADS)
            })

        if position % 3 == 0:
            schedule.append({
                "kind": "bumper",
                "title": "MTV Afterlife Bumper",
                "url": random.choice(BUMPERS)
            })

    return schedule

"""Reading a whole answer from another computer (a calendar, a news feed, Home Assistant, a Hue bridge)."""


async def up_to(content, limit):
    """The first `limit` bytes of an aiohttp answer, all of it when it is shorter.

    content.read(n) alone hands back only the piece that has arrived so far, so an answer that comes in
    more than one piece was cut short."""
    got = bytearray()
    while len(got) < limit:
        piece = await content.read(limit - len(got))
        if not piece:
            break
        got += piece
    return bytes(got)

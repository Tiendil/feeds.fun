import httpcore


class FeedStream(httpcore.AsyncMockStream):
    __slots__ = ("peer", "sent")

    def __init__(
        self, peer: tuple[str, int] | None, response: bytes = b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nfeed"
    ) -> None:
        super().__init__([response])
        self.peer = peer
        self.sent = bytearray()

    def get_extra_info(self, info: str) -> object:
        return self.peer if info == "server_addr" else None

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.sent.extend(buffer)

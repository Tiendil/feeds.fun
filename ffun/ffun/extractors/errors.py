from ffun.core import errors


class Error(errors.Error):
    pass


class InvalidEntryPublicationTime(Error):
    pass


class InvalidFeed(Error):
    pass


class InvalidFeedEntryField(Error):
    pass


class InvalidHtml(Error):
    pass


class InvalidLoadedUrl(Error):
    pass


class InvalidPieceLimit(Error):
    pass


class PieceLimitExceeded(Error):
    pass


class SkipPiece(Error):
    """Stop processing the current piece and discard its derived pieces."""


class UnsupportedDataPiece(Error):
    pass

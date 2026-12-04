import logging
LOGGER = logging.getLogger("gazette_poc")


def debug(*values):
    if LOGGER.isEnabledFor(logging.DEBUG):
        LOGGER.debug(" ".join(map(str, values)))


def configure(level="WARNING"):
    logging.basicConfig(level=getattr(logging, level.upper()), format="%(levelname)s %(message)s")
    LOGGER.setLevel(level.upper())

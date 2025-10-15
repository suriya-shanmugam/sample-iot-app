from enum import IntEnum, Enum


class Mode(IntEnum):
    MANUAL = 0
    SENTRY = 1


class Direction(str, Enum):
    LEFT = 'left'
    RIGHT = 'right'

from enum import Flag, auto


class FileValueTypes(Flag):
    """
    The value types which `SQLiteFileStorage` stores in files, if they are large enough.

    Only types which can be large are available. The selection only applies to new values:
    Values already stored in files remain readable, even if their type is no longer selected.

    Example
    -------
    >>> storage = SQLiteFileStorage("data.sqlite", directory="files", fileTypes=FileValueTypes.DATA | FileValueTypes.STRING)
    """

    DATA = auto()
    """ Binary data, stored unmodified """

    STRING = auto()
    """ Strings, stored as UTF-8 """

    PATH = auto()
    """ Paths, stored with the encoding of the storage """

    LIST = auto()
    """ Lists, stored with the encoding of the storage """

    MAP = auto()
    """ Maps, stored with the encoding of the storage """

    ALL = DATA | STRING | PATH | LIST | MAP
    """ All types which can be stored in files """

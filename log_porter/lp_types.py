import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    pass

DataMap = dict
StringMap = dict[str, str]
LogInfo = (str, str, str, str)
ProjectHost = (str, str)
NodeMap = dict[str, list[dict]]
Timestamp = datetime.datetime
TsRange = (Timestamp, Timestamp)
LogEntries = list[DataMap]

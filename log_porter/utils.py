import datetime
import gzip
import logging
import os
import shutil
import time
from typing import TYPE_CHECKING, Optional, Any

if TYPE_CHECKING:  # pragma:  no cover
    from lp_types import DataMap, Timestamp, StringMap

log = logging.getLogger('log_porter')


def datetime_epoch(dt: "Timestamp") -> int:
    """
    Return given datetime in seconds since epoch
    :param dt: datetime object
    :return: epoch value
    """
    epoch = datetime.datetime.fromtimestamp(0)
    is_dst = time.localtime().tm_isdst
    a = int((dt - epoch).total_seconds())

    if is_dst:
        return a - 3600
    else:
        return a


def local_ts_to_utc(ts: "Timestamp") -> "Timestamp":
    """
    Convert 'local' (un-zoned) timestamp to UTC
    :param ts: Unzoned timestamp
    :return: UTC timestamp
    """
    return ts.astimezone(tz=datetime.timezone.utc)


def get_dot_nested(prop: str, base: "DataMap") -> Optional[Any]:
    """
    Performs nested lookup from a map where nested keys are concatenated together with '.'.
    So, for example, key 'a.b.c' will check map['a']['b']['c']
    :param prop: Dot-separated path of prop
    :param base: Map to find vlaue in
    :return: Resolved property value
    """
    return get_nested(prop.strip().split('.'), base)


def has_dot_nested(prop: str, base: "DataMap") -> bool:
    """
    Whether the base map contains the dot-nested property
    :param prop: Property name
    :param base: Map to check against
    :return: If the key is in the map
    """
    return has_nested(prop.strip().split('.'), base)


def put_dot_nested(base: "DataMap", prop: str, val: Any):
    """
    Put the dot-nested value in the base map
    :param base: Base map
    :param prop: Property name
    :param val: Property value
    """
    put_nested(base, prop.strip().split('.'), val)


def put_nested(base: "DataMap", keys: list[str], val: Any):
    """
    Put a nested key/val in the base map
    :param base: Base map
    :param keys: List of keys (nested)
    :param val: Value for prop
    """
    for k in keys[:-1]:
        if k not in base:
            base[k] = {}
        base = base[k]
    last_key = keys[len(keys) - 1]
    base[last_key] = val


def get_nested(plist: list[str], base: "DataMap") -> Optional[Any]:
    """
    Get nested value from a Map; return None if any key not found
    :param plist: List of nested keys; e.g. if looking for a.b.c, pass ['a', 'b', 'c']
    :param base: Map in which the nested value is to be found
    :return: The value or None if any of the keys don't exist
    """
    for p in range(len(plist)):
        if plist[p] in base:
            base = base[plist[p]]
        else:
            return None
    return base


def has_nested(plist: list[str], base: "DataMap") -> bool:
    """
    Whether nested prop (defined as list of keys) is in base map
    :param plist: List of prop keys
    :param base: Base map
    :return: Whether the prop is in the map
    """
    for p in range(len(plist)):
        if plist[p] in base:
            base = base[plist[p]]
        else:
            return False
    return True


def gunzip(src: str, target: str) -> bool:
    """
    Unzip specified src file using the gzip module into the target file specified.
    :param src: Path to gzipped file
    :param target: Path to unzipped file you want
    :return: Nothing; file written or exception thrown
    """
    try:
        with gzip.open(src, 'rb') as fin:
            with open(target, 'wb') as fout:
                for line in fin:
                    fout.write(line)
    except Exception:
        raise ValueError(f'Error gunzipping file: {src}')
    return True


def create_dir_if_missing(parentdir: str, newdir: str):
    if parentdir:
        newdir = parentdir + '/' + newdir
    try:
        os.mkdir(newdir)
        log.info(f'Created directory: {newdir}')
    except FileExistsError:
        log.debug(f'Directory {newdir} already existed')


def clean_dir_contents(fdir: str):
    for fname in os.listdir(fdir):
        path = os.path.join(fdir, fname)
        try:
            if os.path.isfile(path) or os.path.islink(path):
                os.unlink(path)
            elif os.path.isdir(path):
                shutil.rmtree(path)
        except Exception as ex:
            raise f'Failed to delete {path}.  Exception was : {ex.args[0]}' from ex

def get_org_key_map(key: str) -> "StringMap":
    """
    Read key->org map from file reference in environent var
    :param key: Public Atlas API key
    :return: Map of key->org
    """
    okm_path = os.environ['ORG_KEY_MAP_PATH']
    out = {}
    all_keys = key == 'ALL'
    with open(okm_path, 'r') as f:
        for line in f.readlines():
            okey, korg = line.split('=')
            okey = okey.strip()
            korg = korg.strip()
            if okey == key or all_keys:
                out[okey] = korg
            if okey == key:
                break
    return out

def ts_hr_floor(ts: datetime.datetime) -> datetime.datetime:
    """
    Round ts down to nearest hour
    :param ts: orig
    :return: new ts
    """
    return ts.replace(minute=0, second=0)

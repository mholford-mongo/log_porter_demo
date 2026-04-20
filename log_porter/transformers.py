import datetime
import json
import logging
from typing import TYPE_CHECKING

import isodate

from log_porter.utils import get_dot_nested, create_dir_if_missing, ts_hr_floor

"""
Logic for log mesage transformation
There are log transformers which handle logs of a certain type (mongod, audit, activity)
Each log transformer defines one or more Message transformers which do the actual transformation work
Audit and activity have a single message transformer but Mongod logs have two: mongod and query
Each message transformer extracts fields pertinent to log analytics and stores them in the 'metadata' field of the new doc
The original message is stored in the 'raw' field.  All log messages have a few metadata fields in common that are
stored un-nested in the new doc.
"""

if TYPE_CHECKING:  # pragma: no cover
    from lp_types import DataMap, LogInfo, LogEntries

log = logging.getLogger('transformers')


class LogTransformException(Exception):
    def __init__(self, message: str):
        super().__init__()
        self.message: str = message


class MessageTransformer:
    """
    Transformer for a type of message.  LogTransformers can defined multiple MessageTfransformer.
    for example, we define mongod logs to contain messages of type 'mongod' and 'query'
    """
    log_type: str
    ts_path: str = 't.$date'
    type_indicator: str

    def __init__(self, hostname: str, host_type: str, app_id: str, env: str):
        self.hostname: str = hostname
        self.host_type: str = host_type
        self.app_id: str = app_id
        self.env: str = env

    def derive_blob_name(self, log_ts_str: str) -> str:
        """
        Derive name of blob where this should be stored.
        (Actually blob handling to be arranged in Azure by customer)
        Current strategy is for hourly bins; the name is based on the hour range it will fall into
        :param log_ts: Timestamp of current log
        :return: Name of blob
        """

        def _pad2(val: int) -> str:
            return str(val).rjust(2, "0")
        log_ts = isodate.parse_datetime(log_ts_str)
        ts_floor = ts_hr_floor(log_ts)
        # ts_floor = ts.floor(freq='h')
        ts_ceil = ts_floor + datetime.timedelta(hours=1)
        short_floor_name = f'{ts_floor.year}{_pad2(ts_floor.month)}{_pad2(ts_floor.day)}T{_pad2(ts_floor.hour)}'
        short_ceil_name = f'{ts_ceil.year}{_pad2(ts_ceil.month)}{_pad2(ts_ceil.day)}T{_pad2(ts_ceil.hour)}'
        blob_name = f'{self.log_type}-{short_floor_name}-{short_ceil_name}'
        return blob_name

    def base_transform(self, line: "DataMap") -> "DataMap":
        """
        Do transforms common to all messages.  We add common fields here
        :param line: Log line (map)
        :return: Map of transformed values
        """
        ts = get_dot_nested(self.ts_path, line)
        return {
            'log_id': f'{self.hostname}__{line[self.type_indicator]}__{ts}',
            'app_id': self.app_id,
            'env': self.env,
            'host_type': self.host_type,
            'log_type': self.log_type,
            'link': self.derive_blob_name(ts),
            'timestamp': ts,
            'raw': line
        }

    def transform(self, line: "DataMap") -> "DataMap":
        """
        Do transformation custom to this MessageTransformer.
        Should be overridden by subclasses
        :param line: Log line (map)
        :return:
        """
        pass


class QueryMessageTransformer(MessageTransformer):
    log_type = 'query'
    type_indicator = 'ctx'

    @staticmethod
    def detect_query_type(line: "DataMap") -> str:
        """
        Heuristics for type of query since not clearly specified in query logs
        :param line: Json log line (dict)
        :return: Query type; one of ['find', 'insert', 'update', 'delete', 'aggregate']
        """
        c = line['c']
        if c == 'QUERY':
            return 'find'
        elif c == 'WRITE':
            qtype = get_dot_nested('attr.type', line)
            return qtype if qtype in ['insert', 'update', 'delete', 'aggregate'] else 'unknown'
        elif c == 'COMMAND':
            cmd = get_dot_nested('attr.command', line)
            if not cmd:
                return 'unknown'
            for x in ['find', 'insert', 'update', 'delete', 'aggregate']:
                out = x if x in cmd else None
                if out:
                    return out
            if 'getMore' in cmd:
                ocmd = get_dot_nested('attr.originatingCommand', line)
                if not ocmd:
                    return 'unknown'
                for x in ['find', 'insert', 'update', 'delete', 'aggregate']:
                    out = x if x in ocmd else None
                    if out:
                        return out
            return 'unknown'
        return 'unknown'

    def transform(self, line: "DataMap") -> "DataMap":
        """
        Add query-specific detail to log tform
        :param line: Json log line (dict)
        :return: Dict for tformed log
        """
        tf = self.base_transform(line)
        meta = {
            'LogId': tf['log_id'],
            'AppId': self.app_id,
            'EnvName': self.env,
            'Hostname': self.hostname,
            'HostType': self.host_type,
            'Remote': get_dot_nested('attr.remote', line),
            'QueryCtx': line['ctx'],
            'QueryNs': get_dot_nested('attr.ns', line),
            'QueryDur': get_dot_nested('attr.durationMillis', line),
            'Timestamp': tf['timestamp'],
            'QueryType': self.detect_query_type(line),
            'Link': tf['link']
        }
        tf['metadata'] = meta
        return tf


class MongodMessageTransformer(MessageTransformer):
    """
    Transformer for log entries in mongod.log that are not queries
    """
    log_type = 'mongod'
    type_indicator = 'id'

    def transform(self, line: "DataMap") -> "DataMap":
        tf = self.base_transform(line)
        meta = {
            'LogId': tf['log_id'],
            'AppId': self.app_id,
            'EnvName': self.env,
            'Hostname': self.hostname,
            'HostType': self.host_type,
            'Severity': line['s'],
            'Component': line['c'],
            'Message': line['msg'],
            'Timestamp': tf['timestamp'],
            'LogTypeId': line['id'],
            'Link': tf['link']
        }
        tf['metadata'] = meta
        return tf


class AuditMessageTransformer(MessageTransformer):
    log_type = 'audit'
    type_indicator = 'atype'
    ts_path = 'ts.$date'

    @staticmethod
    def auth_str(raw: list[dict], designator: str) -> str:
        """
        Utility to create <user>@<db> strings separated by comma
        :param raw: raw values
        :param designator: key in raw map holding user
        :return: list of '<user>@<db>' delimited by commas
        """
        users_strs = [f'{u[designator]}@{u["db"]}' for u in raw]
        return ', '.join(users_strs)

    def user_str(self, raw: list[dict]) -> str:
        return self.auth_str(raw, 'user')

    def role_str(self, raw: list[dict]) -> str:
        return self.auth_str(raw, 'role')

    def transform(self, line: "DataMap") -> "DataMap":
        tf = self.base_transform(line)
        tf['metadata'] = {
            'LogId': tf['log_id'],
            'AppId': self.app_id,
            'EnvName': self.env,
            'Hostname': self.hostname,
            'HostType': self.host_type,
            'EventType': line['atype'],
            'LocalUser': f'{get_dot_nested("local.ip", line)}:{get_dot_nested("local.port", line)}',
            'RemoteUser': f'{get_dot_nested("remote.ip", line)}:{get_dot_nested("remote.port", line)}',
            'Users': f'{self.user_str(line["users"])}',
            'Roles': f'{self.role_str(line["roles"])}',
            'Timestamp': f'{get_dot_nested("ts.$date", line)}',
            'Link': tf['link']
        }
        return tf


class ActivityMessageTransformer(MessageTransformer):
    log_type = 'activity'
    type_indicator = 'eventTypeName'
    ts_path = 'created'

    def transform(self, line: "DataMap") -> "DataMap":
        tf = self.base_transform(line)
        tf['metadata'] = {
            'LogId': tf['log_id'],
            'AppId': self.app_id,
            'EnvName': self.env,
            'Hostname': self.hostname,
            'Severity': get_dot_nested('raw.severity', line),
            'EventType': line['eventTypeName'],
            'RemoteUser': get_dot_nested('raw.remoteAddr', line),
            'UserKey': line.get('publicKey', 'NA'),
            'Timestamp': line['created'],
            'Link': tf['link']
        }
        return tf


class LogTransformer:
    """
    Transform logs of a type.  Holds one or more message transformers.
    The mongod log transformer notably has both mongod and query msg transformers
    """

    def __init__(self, log_info: "LogInfo"):
        self.hostname, self.host_type, _, _, self.app_id, self.env = log_info
        self.msg_transformers = {}

    def get_msg_transformer(self, line: "DataMap") -> MessageTransformer:
        """
        Return appropriate MessageTransformer based on msg contents
        :param line: Json log entry
        :return: Msg transformer to use
        """
        pass

    def transform(self, line: "DataMap") -> (str, "DataMap"):
        """
        Finds appropriate MessageTransformer and uses it to transform the log line
        :param line: Json log entry
        :return: Transformed log entry
        """
        msg_tf = self.get_msg_transformer(line)
        return msg_tf.log_type, msg_tf.transform(line)


class MongoLogTransformer(LogTransformer):
    def __init__(self, log_info: "LogInfo"):
        super().__init__(log_info)
        self.msg_transformers = {
            'query': QueryMessageTransformer(self.hostname, self.host_type, self.app_id, self.env),
            'mongod': MongodMessageTransformer(self.hostname, self.host_type, self.app_id, self.env)
        }

    def get_msg_transformer(self, line: "DataMap") -> MessageTransformer:
        if line['msg'] == 'Slow query':
            return self.msg_transformers['query']
        return self.msg_transformers['mongod']


class AuditLogTransformer(LogTransformer):
    def __init__(self, log_info: "LogInfo"):
        super().__init__(log_info)
        self.msg_transformers = {
            'audit': AuditMessageTransformer(self.hostname, self.host_type, self.app_id, self.env)
        }

    def get_msg_transformer(self, line: "DataMap") -> MessageTransformer:
        return self.msg_transformers['audit']


class ActivityLogTransformer(LogTransformer):
    def __init__(self, log_info: "LogInfo"):
        super().__init__(log_info)
        self.msg_transformers = {
            'activity': ActivityMessageTransformer(self.hostname, self.host_type, self.app_id, self.env)
        }

    def get_msg_transformer(self, line: "DataMap") -> MessageTransformer:
        return self.msg_transformers['activity']


def transform_log_lines(log_info: "LogInfo", dump: bool = False) -> dict[str, "LogEntries"]:
    """
    Transforms log lines from given file.  Reads and deserializes each line and passes to the
    appropriate Log Transformer.  Optionally can dump transformed output to files.
    :param log_info: (project,host,file_path) of log to transform
    :param dump: Whether to dump transformed contents (default: False)
    :return: Transformed logs in dict keyed by message type
    """
    try:
        host, host_type, log_type, log_file_path, _, _ = log_info
        output = {}
        conv_map = {
            'activity': ActivityLogTransformer(log_info),
            'audit': AuditLogTransformer(log_info),
            'mongod': MongoLogTransformer(log_info)
        }
        transformer = conv_map[log_type]
        with open(log_file_path, 'r') as infile:
            for line in infile:
                json_input = json.loads(line)
                msg_type, transformed = transformer.transform(json_input)
                if msg_type not in output:
                    output[msg_type] = []
                output[msg_type].append(transformed)

        if dump:
            create_dir_if_missing(None, 'out')
            with open(f'out/tf_logs-{log_type}-{host}.jsonl', 'w') as outf:
                for qtype, entries in output.items():
                    for entry in entries:
                        json.dump(entry, outf)
                        outf.write('\n')

        return output
    except Exception as e:
        log.error(e)
        raise LogTransformException(e.args[0])

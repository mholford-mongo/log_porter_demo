import logging
import os
from psycopg2.errorcodes import UNDEFINED_TABLE
from dotenv import load_dotenv
from pony.orm import Database, PrimaryKey, Set, Required, db_session, select, commit, Optional, ObjectNotFound, \
    DatabaseError, OrmError
import datetime

from pony.orm import count

db = Database() # ORM object to be populated on init
log = logging.getLogger('orm')


class ORMLayerException(Exception):
    def __init__(self, message: str):
        super().__init__()
        self.message: str = message

class ORMEmptyTableException(ORMLayerException):
    def __init__(self, message: str):
        super().__init__(message)


class ORMMissingTableException(ORMLayerException):
    def __init__(self, message: str):
        super().__init__(message)

# Table Mappings for Pony ORM
class FailedRun(db.Entity):
    _table_ = "failed_runs"
    id = PrimaryKey(int, auto=True)
    node_id = Required("Node")
    start_ts = Required(datetime.datetime)
    end_ts = Required(datetime.datetime)


class Node(db.Entity):
    _table_ = "nodes"
    id = PrimaryKey(str)
    org = Required("Org")
    project = Optional(str)
    latest = Required(datetime.datetime)
    is_running = Required(bool)
    failed_runs = Set("FailedRun")


class Org(db.Entity):
    _table_ = "orgs"
    id = PrimaryKey(str)
    nodes = Set("Node")


class ORM:
    def __init__(self, key):
        self.key = key
        self.user = os.environ['PG_USER']
        self.passwd = os.environ['PG_PASSWORD']
        self.host = os.environ['PG_HOST']
        self.database = os.environ['PG_DATABASE']

    def start(self):
        """
        Bootstraps the ORM by binding it to a Postgres connection and creating the mapping to entity classes
        If it doesn't find any orgs, it will run TopoDiscover to get the hosts for the org
        :return:
        """
        try:
            if db.provider is None:
                db.bind(provider='postgres', user=self.user, password=self.passwd, host=self.host, database=self.database)

                db.generate_mapping(check_tables=False)

            with db_session:
                try:
                    if count(o for o in Org) == 0:
                        log.warning(f'!!! - No org in tracking; run Topo Discover to populate')
                        raise ORMEmptyTableException("No orgs found")
                except DatabaseError as e:
                    if e.original_exc.pgcode == UNDEFINED_TABLE:
                        log.warning(f'!!! - Org table not found; run orm.reset() to repopulate')
                        raise ORMMissingTableException("Orgs table missing") from e

            # self.reset()
        except (DatabaseError, OrmError) as e:
            raise ORMLayerException("Error initializing ORM layer") from e

    @staticmethod
    def reset():
        """
        Rebuilds the tracking DB
        :return: None - runs in place
        """
        log.warning(f'!!! - Creating new tracking tables')
        try:
            db.drop_all_tables(with_all_data=True)
            db.create_tables()
            # with db_session:
            #     self.populate_test_data()
        except (DatabaseError, OrmError) as e:
            raise ORMLayerException("Error initializing ORM layer") from e


    ### ORM data access methods

    @db_session
    def create_org(self, org: str):
        """
        Checks for the org in the tracking DB and creates it if not present
        :param org:
        :return:
        """
        try:
            o = Org[org]
        except ObjectNotFound:
            log.info(f'Persisting Org: {org}')
            o = Org(id=org)

    @db_session
    def nodes_for_org(self, org: str):
        """
        Return nodes in org (as known by tracking DB)
        :param org: id of org
        :return: list of Nodes
        """
        result = Node.select(lambda  n: n.org == Org[org])
        return [r.id for r in result]


    @db_session
    def find_zombie_nodes(self, org: str):
        """
        Find any Nodes marked as running but last updated over an hour ago.
        Likely these jobs crashed midway, so we reset to not running.
        On the next cycle, log-porter will try the node again from the same point
        :param org: Id of org
        :return: List of zombie nodes
        """
        bound_ts = datetime.datetime.now() - datetime.timedelta(hours=1)
        result = Node.select(lambda n: n.org == Org[org] and n.is_running == True and n.latest < bound_ts)
        return [r.id for r in result]


    @db_session
    def mark_node_not_running(self, node_id: str):
        try:
            n = Node[node_id]
            n.set(is_running = False)
            commit()

        except ObjectNotFound:
            log.warning(f'!!! - Trying to mark Node {node_id} as not running.  But the Node does not exist')


    @db_session
    def create_node(self, host: str, log_type: str, org: str, project: str, latest: datetime.datetime):
        node_id = f'{host}|||{log_type}'  # node_id is host ip + log_type (mongod or audit) with ||| delim
        try:
            n = Node[node_id]
        except ObjectNotFound:
            log.info(f'Persisting Node: {node_id}')
            n = Node(id=node_id, org=org, project=project, latest=latest, is_running=False)

    @db_session
    def delete_node(self, node_id:str):
        try:
            Node[node_id].delete()
        except ObjectNotFound:
            log.info(f'Node: {node_id} was already deleted')

    @db_session
    def populate_test_data(self):
        """
        Testing purposes only
        """
        def h1(node_num, log_type):
            return f'atlas-4s4uwy-shard-00-0{node_num}.xmcdw.mongodb.net:27017|||{log_type}'

        def h2(node_num, log_type):
            return f'atlas-wmq5m0-shard-00-0{node_num}.xmcdw.mongodb.net:27017|||{log_type}'

        latest_run = datetime.datetime.now() - datetime.timedelta(hours=1)
        o1 = Org(id="5a05659cd383ad74f1cc1047")
        proj = "62e966aff48c7f00c999e33d"
        all_nodes = [h1(n, l) for n in range(3) for l in ['audit', 'mongod']]
        all_nodes.extend([h2(n, l) for n in range(3) for l in ['audit', 'mongod']])
        all_nodes.append(f'{proj}|||activity')
        for node in all_nodes:
            n = Node(id=node, org=o1, latest=latest_run, is_running=False, project=proj)

    @db_session
    def oldest_nonrunning(self, org):
        """
        Find the node in the org that is not currently running that was updated least recently.
        LP uses this to find the node to proces next
        :param org: org id
        :return: Node
        """
        ts_bound = datetime.datetime.now() - datetime.timedelta(minutes=10)
        oldest_node = select(n for n in Node if n.is_running == False and n.latest <= ts_bound).sort_by(
            Node.latest).first()
        if oldest_node is None:
            return None
        oldest_node.is_running = True
        output = oldest_node.to_dict()
        fro = []
        for fr in oldest_node.failed_runs:
            fro.append((fr.start_ts, fr.end_ts))
        output['failed_runs'] = fro
        return output

    @db_session
    def write_node(self, map):
        """
        Updates node with status of job
        :param map: Map of job run info
        :return: None - done in place
        """
        nid = map['id']
        fr_objs = []
        # Wonder if there's a way to do this leveraging the orm?  Hard to know bc the docs are chud
        if 'failed_runs' in map:
            for fr in map['failed_runs']:
                fr_objs.append(FailedRun(node_id=map['id'], start_ts=fr[0], end_ts=fr[1]))
        n = Node[nid]
        n.failed_runs = fr_objs
        del map['failed_runs']
        n.set(**map)
        commit()

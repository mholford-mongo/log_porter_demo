import datetime
import logging

from dotenv import load_dotenv

from log_porter.atlas_client import AtlasClient
from log_porter.orm import ORM, ORMMissingTableException, ORMEmptyTableException, ORMLayerException

log = logging.getLogger('topo_discover')

"""
This app functions to make sure the tracking database gets caught up to changes in the actual Atlas topology
Uses Atlas API to get all nodes for the org and writes to the tracking db such that new nodes are added
If optional prune flag is set, it will compare the nodes in tracking db with the Atlas API call and
also remove nodes that no longer exist
"""
class TopoDiscover:
    def __init__(self, key: str, org: str, prune: bool = False):
        self.key = key
        self.org = org
        self.prune = prune
        self.orm = ORM(self.key)
        try:
            self.orm.start()
        except ORMMissingTableException as e:
            try:
                self.orm.reset()
            except ORMLayerException as e2:
                raise ORMLayerException("Failed to reset ORM layer") from e2
        except ORMEmptyTableException:
            pass

    def run(self):
        load_dotenv(f'{self.key}.env')
        atlas_client = AtlasClient(self.key)

        log.info(f'*** - Get Nodes for org ({self.org})')
        known_nodes: list[str] = []
        if self.prune:
             known_nodes = self.orm.nodes_for_org(self.org)

        self.orm.create_org(self.org)

        latest_time = datetime.datetime.now() - datetime.timedelta(hours=1)
        projects = atlas_client.get_projects_for_org(self.org)
        for proj in projects:
            self.orm.create_node(proj, 'activity', self.org, proj, latest_time)
            node_name = f'{proj}|||activity'
            if node_name in known_nodes:
                known_nodes.remove(node_name)
            hosts = atlas_client.get_hosts_for_project(proj)
            for host in hosts:
                self.orm.create_node(host, 'audit', self.org, proj, latest_time)
                if self.prune:
                    node_name = f'{host}|||audit'
                    if node_name in known_nodes:
                        known_nodes.remove(node_name)
                self.orm.create_node(host, 'mongod', self.org, proj, latest_time)
                if self.prune:
                    node_name = f'{host}|||mongod'
                    if node_name in known_nodes:
                        known_nodes.remove(node_name)

        if self.prune:
            for kn in known_nodes:
                log.warning(f'!!! - Dropping node {kn} from tracking as it no longer exists')
                self.orm.delete_node(kn)

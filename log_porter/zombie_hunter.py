from log_porter.atlas_client import AtlasClientException
from log_porter.discover_app import init_topo_discover
from log_porter.orm import ORM, ORMMissingTableException, ORMLayerException, ORMEmptyTableException
from dotenv import load_dotenv
import logging

log = logging.getLogger('zombie_hunter')

class ZombieHunter:
    def __init__(self, key: str, org: str):
        self.key = key
        self.org = org
        self.orm = ORM(self.key)
        try:
            self.orm.start()
        except ORMMissingTableException as e:
            try:
                self.orm.reset()
            except ORMLayerException as e2:
                raise ORMLayerException("Failed to reset ORM layer") from e2
            try:
                init_topo_discover(key)
            except (ORMLayerException, AtlasClientException) as e3:
                raise ORMLayerException("Error discovering topology to repopulate ORM layer") from e3
        except ORMEmptyTableException as e4:
            try:
                init_topo_discover(key)
            except (ORMLayerException, AtlasClientException) as e4:
                raise ORMLayerException("Error discovering topology to repopulate ORM layer") from e4

    def run(self):
        load_dotenv(f'{self.key}.env')
        zombie_nodes = self.orm.find_zombie_nodes(self.org)
        for zombie in zombie_nodes:
            log.warning(f'!!! - Detected zombie Node: {zombie}.  Marking as NOT running')
            self.orm.mark_node_not_running(zombie)

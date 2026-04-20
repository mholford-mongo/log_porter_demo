import datetime
from typing import Optional, TYPE_CHECKING

from log_porter.atlas_client import AtlasClientException
from log_porter.discover_app import init_topo_discover
from log_porter.orm import ORM, ORMMissingTableException, ORMEmptyTableException, ORMLayerException

if TYPE_CHECKING:
    from lp_types import Timestamp, TsRange


TRACKING_INTERVAL = 300

"""
Controller to handle interaction with tracking db 
"""

class Tracking:
    """
    Wrapper object for Node status
    """
    node_id: str
    org_id: str
    is_running: bool
    latest: Optional["Timestamp"]
    failed: list["TsRange"]
    project: Optional[str]

    def __init__(self, map: dict):
        self.node_id = map.get('id')
        self.org_id = map.get('org')
        self.is_running = map.get('is_running')
        self.latest = map.get('latest')
        self.failed = map.get('failed_runs') or []
        self.project = map.get('project')

    def as_doc(self):
        return {
            'id': self.node_id,
            'org': self.org_id,
            'is_running': self.is_running,
            'latest': self.latest,
            'failed_runs': self.failed
        }


class TrackingController:
    """
    Controls interaction with ORM.  Calls data access methods in orm.py
    """
    def __init__(self, key, org):
        self.key = key
        self.org = org
        self.orm = ORM(self.key)
        try:
            self.orm.start()
        except ORMMissingTableException as e:
            try:
                self.orm.reset()
            except ORMLayerException as e2:
                raise ORMLayerException("Error resetting ORM layer") from e2
            try:
                init_topo_discover(key)
            except (ORMLayerException, AtlasClientException) as e3:
                raise ORMLayerException("Error discovering topology to repopulate ORM layer") from e3
        except ORMEmptyTableException:
            try:
                init_topo_discover(key)
            except (ORMLayerException, AtlasClientException) as e4:
                raise ORMLayerException("Error discovering topology to repopulate ORM layer") from e4

    def find_node_to_run(self):
        oldest = self.orm.oldest_nonrunning(self.org)
        if oldest is None:
            return None
        return Tracking(oldest)

    def write(self, t: Tracking):
        self.orm.write_node(t.as_doc())


def main():
    """
    Testing only
    """
    tc = TrackingController('','o2')
    t2 = tc.find_node_to_run()
    t2.failed.append(
        (datetime.datetime(year=2024, month=1, day=1, hour=15),
         datetime.datetime(year=2024, month=1, day=2, hour=1)))
    tc.write(t2)


if __name__ == '__main__':
    main()

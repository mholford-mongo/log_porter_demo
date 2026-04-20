import logging
from argparse import ArgumentParser
from dotenv import load_dotenv

from log_porter.atlas_client import AtlasClientException
from log_porter.orm import ORMLayerException
from log_porter.topo_discover import TopoDiscover
from log_porter.utils import get_org_key_map

log = logging.getLogger('discover_app')

## App setup for TopoDiscover

class TDA:
    def __init__(self, key: str):
        self.org_key_map = get_org_key_map(key)

    def run(self, prune=False):
        for key, org in self.org_key_map.items():
            log.info(f'**** - {key.upper()} KEY')
            try:
                td = TopoDiscover(key, org, prune)
                td.run()
            except (ORMLayerException, AtlasClientException) as e:
                log.warning(f'!!! - {e.message}')
                continue


def setup_args():
    parser = ArgumentParser(description="Discover org topology")
    parser.add_argument('--pubkey', required=False, action="store", dest="key", help="Atlas API pub key", default="ALL")
    return parser.parse_args()


def init_topo_discover(key: str, prune: bool=False):
    log.info("************************")
    log.info("**** TOPO DISCOVER *****")
    log.info("************************")
    load_dotenv()
    log.info(f'Initialize Topo Discover for key: {key}')
    try:
        app = TDA(key)
        app.run(prune)
    except ORMLayerException as e:
        raise ORMLayerException("Topo Discover run failed") from e
    log.info(f'***** - Topo Discover run complete for key: {key}')


def main():
    args = setup_args()
    init_topo_discover(args.key)


if __name__ == '__main__':
    main()

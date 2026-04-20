from argparse import ArgumentParser
import logging
from dotenv import load_dotenv

from log_porter.orm import ORMLayerException
from log_porter.utils import get_org_key_map
from log_porter.zombie_hunter import ZombieHunter

log = logging.getLogger('zombie_hunter_app')

class ZHA:
    def __init__(self, key: str):
        self.org_key_map = get_org_key_map(key)

    def run(self):
        for key, org in self.org_key_map.items():
            log.info(f'**** - {key.upper()} KEY')
            try:
                zh = ZombieHunter(key, org)
                zh.run()
            except ORMLayerException as e:
                log.warning(f'!!! - {e.message}')
                continue

def setup_args():
    parser = ArgumentParser(description="Find zombie tracking nodes and resuscitate them")
    parser.add_argument('--pubKey', required=False, action="store", dest="key", help="Atlas API pub key", default="ALL")
    return parser.parse_args()



def init_zombie_hunter(key: str):
    log.info("*********************")
    log.info("**** ZOMBIE HUNTER **")
    log.info("*********************")
    load_dotenv()
    log.info(f'Initialize Zombie Hunter for key: {key}')
    try:
        app = ZHA(key)
        app.run()
    except ORMLayerException as e:
        raise ORMLayerException("Zombie Hunter run failed") from e
    log.info(f'**** - Zombie Hunter run complete for key: {key}')

def main():
    args = setup_args()
    init_zombie_hunter(args.key)

if __name__ == '__main__':
    main()
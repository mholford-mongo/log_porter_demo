import logging
from argparse import ArgumentParser
from typing import Any, TYPE_CHECKING

from dotenv import load_dotenv

from log_porter.api_client import DL_DIR
from log_porter.orm import ORMLayerException
from log_porter.processor import Processor
from log_porter.utils import get_org_key_map, create_dir_if_missing

if TYPE_CHECKING:  # pragma: no cover
    pass

ALL_LOG_TYPES = ['mongod', 'audit', 'activity']

log = logging.getLogger('app')


class LPA:
    def __init__(self, key: str):
        """
        Instantiate a LogPorter app for log_type and key (public Atlas API key)
        This will create the tracking and dl dirs if needed, reading an optional mount path
        from the environment (this is for the PVC in kubernetes)
        :param key: Atlas API public key
        """
        self.org_key_map = get_org_key_map(key)
        create_dir_if_missing(None, DL_DIR)

    def run(self) -> None:
        """
        Iterate through requested log types and then key/org pairs.
        Invoke a Proessor to get the logs of iterated type from iterated key/org
        :return: Nothing - runs in place
        """
        for key, org in self.org_key_map.items():
            log.info(f'**** - {key.upper()} KEY')
            try:
                p = Processor(key, org)
                p.run()
            except ORMLayerException as e:
                log.warning(f'!!! - {e.message}')
                continue


def setup_args() -> Any:
    """
    Setup args
    Parses all command line arguments to the script
    """
    parser = ArgumentParser(description='Ship Atlas logs to Azure')
    parser.add_argument('--pubKey', required=False, action="store", dest='key', help='Atlas API pub key', default='ALL')
    return parser.parse_args()


def init_log_porter(key: str):
    """
    Kick off LogPorter app with Key that has reference to the org-key map
    :param key: Atlas pubkey
    :return: None - runs in place
    """
    log.info("********************")
    log.info("**** LOG PORTER ****")
    log.info("********************")
    load_dotenv()
    log.info(f'Initialize Log Porter for key: {key}')
    app = LPA(key)
    app.run()
    log.info(f'***** - Log Porter run complete for key: {key}')


def main():
    args = setup_args()
    init_log_porter(args.key)


if __name__ == '__main__':
    main()

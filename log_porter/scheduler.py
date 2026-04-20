import functools
import time
from argparse import ArgumentParser

import schedule
import logging
from log_porter.app import init_log_porter
from log_porter.discover_app import init_topo_discover
from log_porter.zh_app import init_zombie_hunter

log = logging.getLogger('scheduler')

# Adapted from schedule.py docs
def catch(cxl_on_fail=False):
    """
    Decorator that applies exception checks to job runs.
    Without this, if a Job fails it cancels the whole app.
    :param cxl_on_fail:
    :return:
    """
    def decorator(job_func):
        @functools.wraps(job_func)
        def wrapper(*args, **kwargs):
            try:
                return job_func(*args, **kwargs)
            except:
                import traceback
                log.warning(f'!!! - Job failed ({traceback.format_exc()})')
                if cxl_on_fail:
                    return schedule.CancelJob
        return wrapper
    return decorator

@catch()
def run_log_porter(key):
    init_log_porter(key)


@catch()
def run_topo_discover(key, prune=False):
    init_topo_discover(key, prune)


@catch()
def run_zombie_hunter(key):
    init_zombie_hunter(key)


def setup_args():
    parser = ArgumentParser(description="Schedule log porting jobs")
    parser.add_argument('--pubKey', required=False, action="store", dest="key", help="Atlas API pub key", default="ALL")
    return parser.parse_args()


def main():
    args = setup_args()
    key = args.key

    # Regular (every 5 min) Log pull
    schedule.every(5).minutes.do(run_log_porter, key=key)

    # Regular (hourly) topology update
    schedule.every().hours.at("00:00").do(run_topo_discover, key=key)

    # Topology update with pruning of inactive nodes (every 6 hr)
    schedule.every(6).hours.at("30:00").do(run_topo_discover, key=key, prune=True)

    # Find and revive zombies (every 2 hr)
    schedule.every(2).hours.at("11:06").do(run_zombie_hunter, key=key)

    while True:
        schedule.run_pending()
        time.sleep(1)
    #
    # schedule.run_all(500)   # For testing.  This will run any schedule task immediately
    # if you uncomment the above, comment out all but the task you want to test
    # also comment out the schedule.run_pending loop

if __name__ == '__main__':
    main()

import datetime
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

from log_porter.api_client import DL_DIR
from log_porter.atlas_client import AtlasClient, AtlasClientException
from log_porter.azure_client import AzureClient, AzureClientException
from log_porter.tracking import TrackingController, TRACKING_INTERVAL
from log_porter.transformers import transform_log_lines, LogTransformException
from log_porter.utils import clean_dir_contents

if TYPE_CHECKING:  # pragma: no cover
    from lp_types import TsRange, ProjectHost

log = logging.getLogger('processor')

TRACKING_DIR = '.tracking'


@dataclass
class Job:
    """
    A single log pull
    """
    type: str
    ts_range: "TsRange"
    failed: bool = False

    def log_str(self) -> str:
        """
        How the Job represents itself in the logs
        :return: String with type and time-range
        """
        return f'{self.type}: {self.ts_range[0].isoformat(timespec="milliseconds")} -> ' \
               f'{self.ts_range[1].isoformat(timespec="milliseconds")}'


def merge_jobs(jobs: list[Job]) -> list[Job]:
    """
    Reduce overlapping jobs; e.g. from past fails
    :param jobs: Original list of Jobs
    :return: List of non-overlapping Jobs
    """
    ## Currently this squashes all the failed jobs into one along with the current job
    ## which defeats the purpose of having the list.  I think better would be to either:
    ## (a) eliminate the failed_runs and just use the latest TS; add a time threshold for how
    ## long a window of time to retrieve (to prevent overloading if it falls way behind) and update
    ## the latest TS accordingly OR
    ## (b) have the "current" job (Defined by latest) run after any failed_jobs as a separate run
    output = []
    jtype = jobs[0].type
    ts_ranges: list["TsRange"] = [j.ts_range for j in jobs]
    saved: list["TsRange"] = list(ts_ranges[0])
    for start, end in sorted([sorted(t) for t in ts_ranges]):
        if start <= saved[1]:
            saved[1] = max(saved[1], end)
        else:
            output.append(Job(jtype, saved))
            saved[0] = start
            saved[1] = end
    output.append(Job(jtype, saved))
    return output


class Processor:
    def __init__(self, key: str, org: str):
        """
        Processor runs jobs for specified log_type in specified org using specified key
        :param key: Atlas Public API key
        :param org: Org id
        :param log_type: Type of logs; one of ['mongod', 'audit', 'activity']
        """
        self.key: str = key
        self.org: str = org
        self.tracking_controller = TrackingController(self.key, self.org)

    def run(self):
        """
        Create Jobs and run them for each host (or project, depending on log type) in the org.
        Reads in the <pubkey>.env file for the pubkey to get variables.
        Works with the Tracking facility (curr. a postgres db) to check for past failed jobs and creates new Jobs for them
        Creates a job for the latest log pull which is based on the `latest` field of the tracking file.
        (If there is no `latest` ts (e.g. b/c we are running for the first time), 10 min ago is used as the start ts)
        (Bounds are this `latest` ts up to 5 mins from current time.  NB: logs take ~5 min to be available in the API)
        Jobs are merged if there is overlap in the ts range they are pulling.
        Each Job is fired sequentially and does the following: (a) pulls logs from atlas; (b) transforms the logs;
        (c) pushes transformed logs to the Event Hub
        If a Job fails at any point, its ts range is marked in the Tracking db so it can be retried later.
        At conclusion of the Job, the `latest` field in the Tracking file is populated with the end ts.
        Latest is updated even on failure.  This is so that transient failures in individual log entries will not
        lead to pods repeatedly crashing on larger and larger ranges of logs.
        An updated Tracking file is written when the process concludes.

        :return: Nothing - runs in place
        """
        load_dotenv(f'{self.key}.env')
        atlas_client = AtlasClient(self.key)

        while True:
            log.info(f'*** - Get Least Recent Host for org ({self.org})')
            tracking = self.tracking_controller.find_node_to_run()
            if tracking is None:
                log.info(f'*** - No Nodes within range to update')
                break
            host, log_type = tracking.node_id.split('|||')
            project = tracking.project
            jobs = []
            log.info(f'*** - Processing: {tracking.node_id}')
            # add any older failed jobs
            if len(tracking.failed) > 0:
                for (start, end) in tracking.failed:
                    job = Job(log_type, (start, end))
                    log.info(f'Adding previous failed job: ({job.log_str()})')
                    jobs.append(job)

            start_ts = tracking.latest + datetime.timedelta(milliseconds=1)
            end_ts = datetime.datetime.now() - datetime.timedelta(seconds=TRACKING_INTERVAL)

            # assign current job
            job = Job(log_type, (start_ts, end_ts))
            log.info(f'Adding current job: ({job.log_str()}')
            jobs.append(job)

            log.info(f'Merging {len(jobs)} jobs')
            jobs = merge_jobs(jobs)
            log.info(f'Merged jobs: {[j.log_str() for j in jobs]}')
            tracking.failed = []  # regenerate the failed list b/c the time ranges will have changed due to merging

            for job in jobs:
                log.info(f'** - Running Job: ({job.log_str()})')
                failed = False
                logs = []

                ## Pull logs from Atlas
                try:
                    log.info(f'* - Pull logs from Atlas ({job.log_str()})')
                    logs = atlas_client.pull_logs(host, project, log_type, job.ts_range)
                except AtlasClientException as e:   # Log the exception and move on
                    log.error(f'Job {job.log_str()} failed with exception: {e.message}')
                    if not job.failed:  # Is it a new failure?  If so, add to tracking
                        tracking.failed.append(job.ts_range)
                        continue

                ## Transform logs
                log_entries = []
                for log_info in logs:
                    try:
                        log.info(f'* - Transform logs ({job.log_str()})')
                        tf_map = transform_log_lines(log_info)  # , dump=True)
                        for log_type, entries in tf_map.items():
                            log_entries.extend(entries)
                            log.info(f'Transformed {len(entries)} of type ({log_type}) Total: {len(log_entries)}')
                    except LogTransformException as e:
                        log.error(e.message)
                        if not job.failed:  # Is it a new failure?  If so, add to tracking
                            failed = True
                            tracking.failed.append(job.ts_range)
                            break

                if failed:   # Move on from transform failures; they will be retried later
                    continue

                ## Push logs
                try:
                    azure_client = AzureClient()
                    log.info(f'* - Push logs to Event Hub ({job.log_str()})')
                    azure_client.push_logs_to_event_hub(log_entries, credentials=DefaultAzureCredential())
                except AzureClientException as e:
                    log.error(f'Job {job.log_str()} failed with exception: {e.message}')
                    failed = True
                    tracking.failed.append(job.ts_range)

                log.info(f'* - Job: {job.log_str()} completed')
                log.info(f'Job {"failed" if failed else "Succeeded"}')

                if not failed:
                    # SUCCESS
                    if job.failed:  # Job was previously marked failed; but now it succeeded
                        tracking.failed.remove(job.ts_range)

                tracking.latest = job.ts_range[1]
            log.info(f'** Processing for {tracking.node_id} complete')

            ## Update tracking status
            tracking.is_running = False
            self.tracking_controller.write(tracking)

            clean_dir_contents(DL_DIR)

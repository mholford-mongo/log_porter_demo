import json
import logging
import os
from typing import TYPE_CHECKING

from requests.auth import HTTPDigestAuth
from log_porter.api_client import ApiClient, ApiClientException, DL_DIR
from log_porter.utils import datetime_epoch, local_ts_to_utc, gunzip

if TYPE_CHECKING:  # pragma: no cover
    from lp_types import StringMap, DataMap, ProjectHost, TsRange, LogInfo

MONGOD = 'MONGOD'
AUDIT = 'AUDIT'
QUERY = 'QUERY'
ACTIVITY = 'ACTIVITY'
LOG_TYPES = [MONGOD, AUDIT, ACTIVITY]
LOG_TYPE_MAP = {
    MONGOD: 'mongodb',
    AUDIT: 'mongodb-audit-log',
    QUERY: 'mongodb'
}
log = logging.getLogger('atlas_client')


class AtlasClientException(Exception):
    def __init__(self, message: str):
        super().__init__()
        self.message: str = message


class AtlasClient(ApiClient):
    accept_atlas_json = {'Accept': 'application/vnd.atlas.2023-02-01+json'}
    accept_atlas_gzip = {'Accept': 'application/vnd.atlas.2023-02-01+gzip'}
    content_type_json = {'Content-Type': 'application/vnd.atlas.2023-01-01+json'}

    def __init__(self, key):
        """
        Instantiate an Atlas Client using the provided public API key.
        Private key is read from the environment
        :param key: Public API key
        """
        super().__init__()
        self.pub_key: str = key
        self.priv_key: str = os.environ['ATLAS_PRIV_KEY']
        self.base_uri: str = os.getenv(
            'ATLAS_URI') if 'ATLAS_URI' in os.environ else 'https://cloud.mongodb.com/api/atlas/v2'
        self.endpoints: "DataMap" = {
            'NODE_MAP': lambda project: f'{self.base_uri}/groups/{project}/processes',
            'LOGS': lambda proj, host, log_type: f'{self.base_uri}/groups/{proj}/clusters/{host}/logs/{log_type}.gz',
            'EVENTS': lambda project: f'{self.base_uri}/groups/{project}/events',
            'ORGS': lambda org: f'{self.base_uri}/orgs/{org}/groups',
            'HOST': lambda proj, host: f'{self.base_uri}/groups/{proj}/processes/{host}',
            'PROJ': lambda proj: f'{self.base_uri}/groups/{proj}'
        }

    def req_args(self, headers: "StringMap", params: "DataMap" = None, data: str = None) -> "DataMap":
        """
        Adds Digest Auth for Atlas API calls
        """
        args = super().req_args(headers, params if params else {}, data)
        args['auth'] = HTTPDigestAuth(self.pub_key, self.priv_key)
        return args

    def get_all_hosts_for_org(self, org: str) -> list["ProjectHost"]:
        """
        Gets (project, host) info for all projects in the org.
        :param org: Org id
        :return: List of (project, host)s in the org
        """
        hosts = []
        try:
            projects = self.get_projects_for_org(org)
            for proj in projects:
                hosts.extend([(proj, h) for h in self.get_hosts_for_project(proj)])
        except AtlasClientException as e:
            raise e
        log.info(f'Found {len(hosts)} hosts for {org}')
        return hosts

    def get_hosts_for_project(self, proj: str) -> list[str]:
        """
        Gets all host ids for the given project
        :param proj: project id
        :return: list of hostnames
        """
        hosts = []
        try:
            endpt = self.endpoints['NODE_MAP'](proj)
            resp = self.get(endpt, self.accept_atlas_json, {}, f'Get hosts for {proj} project')
            doc = resp.json()
            for d in doc['results']:
                hosts.append(d['id'])
        except ApiClientException as e:
            raise AtlasClientException(e.message)
        except KeyError as e:
            raise AtlasClientException(f"Key '{e.args[0]}' not found in doc")

        return hosts

    def get_app_id_and_env_from_project(self, proj: str) -> tuple[str, str]:
        """
        Gets app id and env, parsed from the project name on `-`
        :param proj: project id
        :return: tuple of (app_id, env)
        """
        app_id = ""
        env = ""
        try:
            endpt = self.endpoints['PROJ'](proj)
            resp = self.get(endpt, self.accept_atlas_json, {}, f'Get Project Name for {proj} project')
            doc = resp.json()
            
            proj_name = doc['name'].split('_')
                
            app_id = proj_name[0]
            env = proj_name[1]

        except ApiClientException as e:
            raise AtlasClientException(e.message)
        except KeyError as e:
            raise AtlasClientException(f"Key '{e.args[0]}' not found in doc")

        return app_id, env

    def get_projects_for_org(self, org: str) -> list[str]:
        """
        Get project id's for each project in the org
        :param org: Org id
        :return: List of project ids
        """
        projects = []
        try:
            endpt = self.endpoints['ORGS'](org)
            resp = self.get(endpt, self.accept_atlas_json, {}, f'Get projects for {org} org')
            doc = resp.json()

            for d in doc['results']:
                projects.append(d['id'])
        except ApiClientException as e:
            raise AtlasClientException(e.message)
        except KeyError as e:
            raise AtlasClientException(f"Key '{e.args[0]}' not found in doc")

        return projects

    def get_node_type(self, project: str, host: str) -> str:
        try:
            endpt = self.endpoints['HOST'](project, host)
            resp = self.get(endpt, self.accept_atlas_json, {}, f'Get node type for {host}')
            doc = resp.json()
            return doc['typeName']
        except ApiClientException as e:
            raise AtlasClientException(e.message) from e
        except KeyError as e2:
            raise AtlasClientException(f"Key '{e2.args[0]}' not found in doc") from e2

    def pull_logs(self, host: str, project: str, log_type: str, ts_range: "TsRange") -> list["LogInfo"]:
        """
        Use Atlas API to pull logs of given type from specified (project,host) for given time range
        :param project: Atlas project
        :param host: Atlas host
        :param log_type: Type of logs. One of ['mongod', 'audit', 'activity']
        :param ts_range: (start, end) timestamps to pull
        :return: List of (project, log_type, file_path) pulled.
        Note file reference by file_path is populated with data by this fn
        """
        logs = []
        app_id, env = self.get_app_id_and_env_from_project(project)
        if log_type in ['mongod', 'audit']:
            qargs = {
                'startDate': datetime_epoch(ts_range[0]),
                'endDate': datetime_epoch(ts_range[1])
            }
            out_file = f'{DL_DIR}/{host}-{log_type}.log'
            try:
                host_type = self.get_node_type(project, host)
                self.retrieve_logs_file(project, host, log_type, qargs, out_file)
            except AtlasClientException as e:
                raise e
            logs.append((host, host_type, log_type, out_file, app_id, env))
        else:
            qargs = {
                'minDate': local_ts_to_utc(ts_range[0]).isoformat(),
                'maxDate': local_ts_to_utc(ts_range[1]).isoformat()
            }
            out_file = f'{DL_DIR}/{project}-activity.log'
            self.retrieve_events(project, qargs, out_file)
            logs.append((project, None, log_type, out_file))
        return logs

    def retrieve_logs_file(self, project: str, node_id: str, log_type: str, qargs: "DataMap", fname: str) -> None:
        """
        Retrieve logs from a single host.  Called by retrieve_logs.
        :param project: Project
        :param node_id: ID of node
        :param log_type: Type of logs to pull
        :param qargs: Args to the api call
        :param fname: File name
        """
        try:
            log.info(f'Start downloading logs for {node_id}')
            host_id = node_id[:node_id.index(':')] if ':' in node_id else node_id
            mapped_log_type = LOG_TYPE_MAP[log_type.upper()]
            endpt = self.endpoints['LOGS'](project, host_id, mapped_log_type)

            resp = self.get(endpt, self.accept_atlas_gzip, qargs, 'Download logs')
        except ApiClientException as e:
            raise AtlasClientException(e.message)

        try:
            gz_fname = f'{fname}.gz'

            with open(gz_fname, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=128):
                    f.write(chunk)
            log.info(f'Finished downloading logs for {node_id}')

            log.info(f'Unzipping logs for {node_id}')
            gunzip(gz_fname, fname)
        except ValueError as e:
            raise AtlasClientException(e.args[0])

    def retrieve_events(self, project: str, qargs: "DataMap", fname: str) -> None:
        """
        Retrieve events (as would be seen in Activity Feed).
        :param project: Name of project to get events from
        :param qargs: Args to API call; set date range
        :param fname: Name of file to dump results to
        :return: None- file written in place
        """
        try:
            endpt = self.endpoints['EVENTS'](project)
            log.info(f'Find events for {project}')

            resp = self.get(endpt, self.accept_atlas_json, qargs, 'Retrieve Events')
            jresp = resp.json()

            with open(fname, 'w') as f:
                for r in jresp['results']:
                    json.dump(r, f)
                    f.write('\n')

        except ApiClientException as e:
            raise AtlasClientException(e.message)

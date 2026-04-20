import logging
import os
from typing import TYPE_CHECKING, Any, Optional

import requests
from requests import Response, Session

if TYPE_CHECKING:  # pragma: no cover
    from lp_types import StringMap, DataMap

log = logging.getLogger('api_client')

DL_DIR = '.dl'


class ApiClientException(Exception):
    def __init__(self, message: str):
        super().__init__()
        self.message: str = message


class ApiClient:
    """
    Client for a REST api.
    """
    def __init__(self):
        """
        Define proxy if applicable.  Subclasses could add stuff here
        """
        self.session: Optional[Session] = None
        # Only PROXY_HOST is required.  TYPE defaults to 'http' and USER/PASS to None
        if 'PROXY_HOST' in os.environ:
            self.proxy = (os.getenv('PROXY_TYPE') or 'http', os.environ['PROXY_HOST'], os.getenv('PROXY_USER'),
                          os.getenv('PROXY_PASSWORD'))

    def req_args(self, headers: "StringMap", params: "DataMap" = None, data: str = None) -> "DataMap":
        """
        Map of args to be passed to the client
        :param headers: HTTP headers
        :param params: Query params
        :param data: Data (if POSTing)
        :return: Map of arguments
        """
        args = {
            "headers": headers,
            "verify": True,
            "params": params if params else {},
            "data": data
        }
        if hasattr(self, 'proxy'):
            (type, host, user, password) = self.proxy
            protocol = 'http' if type in ['http', 'socks'] else 'https'
            ups = f'{user}:{password}@' if len(user) > 0 else ''
            args['proxies'] = {protocol: f'{protocol}://{ups}{host}'}

        return args

    def api_call(self, endpt: str, headers: "StringMap", params: "DataMap", log_name: str, method: str = 'GET',
                 data: str = None) -> "Response":
        """
        Creates REST call to OM by applying passed in parameters along with default arguments.
        Defaults include application of Digest Auth and setting verify to false
        The call is wrapped with log info on request status
        :param endpt: REST endpoint URI
        :param headers: Headers to attach to request
        :param params: Query params for request
        :param log_name: How to refer to the request in the logs
        :param method: REST method (default: GET)
        :param data: Data to post on the request (default: None)
        :return: Response document
        """
        try:
            log.debug(f'Issuing {log_name} request')
            if not self.session:
                self.session = requests.session()
            args = self.req_args(headers, params, data)
            if method == 'POST':  # pragma: no cover
                resp = self.session.post(endpt, **args)
            elif method == 'DELETE':  # pragma: no cover
                resp = self.session.delete(endpt, **args)
            else:
                resp = self.session.get(endpt, **args)
            log.debug(f'Request sent: {resp.request.url}')
            log.info(f'{log_name} request returned status: {resp.status_code}')
        except Exception as e:
            raise ApiClientException(e.args[0])
        return resp

    def get(self, endpt: str, headers: "StringMap", params: "DataMap", log_name: str) -> "Response":
        """
        Sends a GET request to OM
        :param endpt: Endpoint URI
        :param headers: Headers to apply
        :param params: Query params (if any)
        :param log_name: How to refer to the request in the logs
        :return: Response doc
        """
        try:
            return self.api_call(endpt, headers, params, log_name)
        except ApiClientException as e:
            raise e

    def post(self, endpt: str, headers: "StringMap", params: "DataMap", log_name: str,
             data: Optional[Any] = None) -> "Response":  # pragma: no cover
        """
        Sends a POST request to Om
        :param endpt: Endpoint URI
        :param headers: Headers to apply
        :param params: Query params (if any)
        :param log_name: How to refer to the request in the logs
        :param data: Data to POST
        :return:  Response doc
        """
        # Note we're treating params as what to post; if we need separate qparams, will need to revisit
        try:
            return self.api_call(endpt, headers, params, log_name, 'POST', data)
        except ApiClientException as e:
            raise e

    def delete(self, endpt: str, log_name: str) -> "Response":  # pragma: no cover
        """
        Sends a DELETE request to OM
        :param endpt: Endpoint URI
        :param log_name: How to refer to the request in the logs
        :return: Reponse Doc
        """
        try:
            return self.api_call(endpt, {}, {}, log_name, 'DELETE')
        except ApiClientException as e:
            raise e

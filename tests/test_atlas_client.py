import datetime
import json
import os
import unittest
from unittest import mock

from requests import Session, Response

from log_porter.api_client import ApiClientException
from log_porter.atlas_client import AtlasClient, AtlasClientException
from dotenv import load_dotenv

from log_porter.utils import create_dir_if_missing

MOCK_ORG_GROUPS_DOC = {
    'results': [{'id': 'G1'}, {'id': 'G2'}]
}

MOCK_ORG_GROUPS_DOC2 = {
    'results': [{'not_id': 'G3'}]
}

MOCK_GROUP_HOSTS_DOC1 = {
    'results': [{'id': 'H111'}, {'id': 'H222'}]
}

MOCK_GROUP_HOSTS_DOC2 = {
    'results': [{'id': 'H333'}]
}
MOCK_GROUP_HOSTS_DOC3 = {
    'results': [{'not_id': 'H333'}]
}


class MockRequest:
    url = 'abc.com'


class MockResponse:
    def __init__(self, json_data, status_code):
        self.json_data = json_data
        self.status_code = status_code
        self.request = MockRequest()

    def json(self):
        return self.json_data

    def close(self):
        pass

    def content_file(self):
        return 'resources/bogus_log.log.gz'

    def iter_content(self, chunk_size):
        content = None
        cwd = os.getcwd()
        with open(self.content_file(), 'rb') as f:
            content = f.read()
        p = 0
        while p < len(content):
            yield content[p: p + chunk_size]
            p += chunk_size


class ExceptionThrowingResponse:
    def __init__(self):
        pass


# class MockSession(Session):
#     def get(self, url, *, params=..., data=..., headers=..., cookies=..., files=..., auth=..., timeout=...,
#             allow_redirects=..., proxies=..., hooks=..., stream=..., verify=..., cert=..., json=...) -> Response:
#         return mock_get_map[url]

class MockSession(Session):
    def get(self, url, **kwargs):
        return mock_get_map[url]


def _base(num: int = 1):
    mod = '' if num == 1 else num
    return f'http://fakeatlas{mod}.com/api/atlas/v2'


mock_get_map = {
    f'{_base()}/orgs/bogusOrg/groups': MockResponse(MOCK_ORG_GROUPS_DOC, 200),
    f'{_base()}/orgs/bogusOrgBad/groups': MockResponse(MOCK_ORG_GROUPS_DOC2, 200),
    f'{_base()}/orgs/bogusOrgEx/groups': ExceptionThrowingResponse(),
    f'{_base()}/groups/G1/processes': MockResponse(MOCK_GROUP_HOSTS_DOC1, 200),
    f'{_base()}/groups/G2/processes': MockResponse(MOCK_GROUP_HOSTS_DOC2, 200),
    f'{_base()}/groups/G3/processes': ExceptionThrowingResponse(),
    f'{_base()}/groups/G4/processes': MockResponse(MOCK_GROUP_HOSTS_DOC3, 200),
    f'{_base()}/groups/G1/clusters/H111/logs/mongodb.gz': MockResponse({}, 200),
    f'{_base()}/groups/G6/clusters/H666/logs/mongodb.gz': ExceptionThrowingResponse(),
    f'{_base()}/bad': ExceptionThrowingResponse()
}


def mocked_get(*args, **kwargs):
    addr = args[0]
    return mock_get_map[addr]


@mock.patch('log_porter.api_client.requests.sessions.Session.get', side_effect=mocked_get)
class AtlasClientTests(unittest.TestCase):
    def test_get(self, mocked_get):
        load_dotenv('resources/testenv')
        ac = AtlasClient('bogus')
        try:
            ac.get('http://fakeatlas.com/api/atlas/v2/bad', {}, {}, '')
        except ApiClientException as e:
            self.assertEqual("'ExceptionThrowingResponse' object has no attribute 'request'", e.message)

    def test_get_all_hosts_for_org(self, mocked_get):
        load_dotenv('resources/testenv')
        ac = AtlasClient('bogus')
        hosts = ac.get_all_hosts_for_org('bogusOrg')
        self.assertEqual(3, len(hosts))
        self.assertIn(('G1', 'H111'), hosts)
        self.assertIn(('G1', 'H222'), hosts)
        self.assertIn(('G2', 'H333'), hosts)

        try:
            hosts = ac.get_all_hosts_for_org('bogusOrgBad')
        except AtlasClientException as e:
            self.assertEqual("Key 'id' not found in doc", e.message)

        try:
            groups = ac.get_projects_for_org('bogusOrgEx')
        except AtlasClientException as e:
            self.assertEqual("'ExceptionThrowingResponse' object has no attribute 'request'", e.message)

        try:
            hosts = ac.get_hosts_for_project('G3')
        except AtlasClientException as e:
            self.assertEqual("'ExceptionThrowingResponse' object has no attribute 'request'", e.message)

        try:
            hosts = ac.get_hosts_for_project('G4')
        except AtlasClientException as e:
            self.assertEqual("Key 'id' not found in doc", e.message)

    # def test_pull_logs(self, mocked_get):
    #     load_dotenv('resources/testenv')
    #     create_dir_if_missing('', '.dl')
    #     ac = AtlasClient('bogus')
    #     time_frame = (datetime.datetime(year=2024, month=1, day=1), datetime.datetime(year=2024, month=2, day=1))
    #     log_infos = ac.pull_logs('G1', 'H111', 'mongod', time_frame)
    #     self.assertEqual(1, len(log_infos))
    #     li = log_infos[0]
    #     self.assertEqual('H111', li[0])
    #     self.assertEqual('mongod', li[1])
    #     self.assertEqual('.dl/H111-mongod.log', li[2])
    #
    #     try:
    #         ac.retrieve_logs_file('G6', 'H666', 'mongod', {}, 'bogus')
    #     except AtlasClientException as e:
    #         self.assertEqual("'ExceptionThrowingResponse' object has no attribute 'request'", e.message)

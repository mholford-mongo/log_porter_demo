import os
import unittest
from unittest import mock
from dotenv import load_dotenv
from requests import Session, Response

from log_porter.azure_client import AzureClient

MOCK_ACCESS_TOKEN_DOC = {
    'access_token': 'hereyougo',
    'id': 1234,
    'other': 'content'
}

MOCK_DCE_ERR_DOC = {
    'error': {
        'message': 'Ah Nuts'
    }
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


class MockSession(Session):
    def post(self, url, *, params=..., data=..., headers=..., cookies=..., files=..., auth=..., timeout=...,
             allow_redirects=..., proxies=..., hooks=..., stream=..., verify=..., cert=..., json=...) -> Response:
        return mock_post_map[url]


def _base(num: int = 1):
    mod = '' if num == 1 else num
    return f'http://fakemsft{mod}.com'


mock_post_map = {
    f'{_base()}/fakeTenant/oauth2/v2.0/token': MockResponse(MOCK_ACCESS_TOKEN_DOC, 200),
    f'{_base()}/dataCollectionRules/fakeDcrId/streams/fakeTable': MockResponse({}, 200),
    f'{_base(2)}/dataCollectionRules/fakeDcrId/streams/fakeTable': MockResponse(MOCK_DCE_ERR_DOC, 403)
}


def mocked_post(*args, **kwargs):
    addr = args[0]
    return mock_post_map[addr]


# @mock.patch('log_porter.api_client.requests.sessions.Session.post', side_effect=mocked_post)
# class AzureClientTests(unittest.TestCase):
#     def test_get_access_token(self, mocked_post):
#         load_dotenv('resources/testenv')
#         ac = AzureClient()
#         token = ac.get_access_token()
#         self.assertEqual('hereyougo', token)
#
#     def test_push_logs_to_dce(self, mocked_post):
#         load_dotenv('resources/testenv')
#         ac = AzureClient()
#         fake_logs = [{}]
#         ac.endpoints['DCE'] = lambda \
#             log_type: f"{os.environ['AZURE_DCR_INGESTION_URI']}/dataCollectionRules/fakeDcrId/streams/fakeTable"
#         resp = ac.push_logs_to_dce('mongod', fake_logs)
#         self.assertEqual(200, resp.status_code)
#
#         load_dotenv('resources/testenv2', override=True)
#         ac2 = AzureClient()
#         ac2.endpoints['DCE'] = lambda \
#                 log_type: f"{os.environ['AZURE_DCR_INGESTION_URI']}/dataCollectionRules/fakeDcrId/streams/fakeTable"
#         resp = ac2.push_logs_to_dce('mongod', fake_logs)
#         self.assertEqual(403, resp.status_code)
#         self.assertEqual('Ah Nuts', resp.json()['error']['message'])
#
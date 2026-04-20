import json
import logging
import os
from typing import TYPE_CHECKING, Any

from azure.eventhub import EventHubProducerClient, EventData

from log_porter.api_client import ApiClient

if TYPE_CHECKING:  # pragma: no cover
    from lp_types import LogEntries, DataMap

log = logging.getLogger('azure_client')


class AzureClientException(Exception):
    def __init__(self, message: str):
        super().__init__()
        self.message: str = message


class AzureClient(ApiClient):
    def __init__(self) -> None:
        super().__init__()
        self.token_uri: str = os.getenv(
            'AZURE_TOKEN_URI') if 'AZURE_TOKEN_URI' in os.environ else 'https://login.microsoftonline.com/'
        self.endpoints: "DataMap" = {
            'EVENT_HUB': lambda: os.environ['EVENT_HUB_FQ_NS'],
            'TOKEN': lambda tenant: f'{self.token_uri}/{tenant}/oauth2/v2.0/token'
        }

    def push_logs_to_event_hub(self, logs: "LogEntries", credentials: Any) -> None:
        """
        Push log lines to Azure Event hub
        :param logs: Log entries
        :param credentials: Credentials to Azure API
        :return: None
        """
        try:
            eh_name = os.environ['EVENT_HUB_NAME']
            log.info(f'Connecting to {eh_name} Event Hub')
            producer = EventHubProducerClient(fully_qualified_namespace=self.endpoints['EVENT_HUB'](),
                                              eventhub_name=eh_name, credential=credentials)
            batch = producer.create_batch()

            ttl_sent: int = 0
            for entry in logs:
                edata = EventData(json.dumps(entry))
                # Try to add data; catch exception if batch is full.  In that case, push the batch and create a new one
                try:
                    batch.add(edata)
                except ValueError as e:
                    if e.args[0].startswith('EventDataBatch has reached its size limit'):
                        log.debug(f'Sending batch of {len(batch)}')
                        ttl_sent += len(batch)
                        producer.send_batch(batch)
                        log.info(f'Batch of {len(batch)} sent. {len(logs) - ttl_sent} entries remain')
                        batch = producer.create_batch()
                        # BUG? - I think the edata entry needs to be added to the new batch..
                        # batch.add(edata)
                        continue
            log.info(f'Sending batch of {len(batch)}')
            producer.send_batch(batch)
            log.info(f'Batch of {len(batch)} sent')
            producer.close()
        except Exception as e:
            log.error(e)
            raise AzureClientException(e.args[0])

# Logporter - Log transport application

## Intro
The Logporter application is designed to transfer logs from Atlas deployments to an Event Hub in Azure.  It operates on a scheduled basis and takes measures to prevent any log entries from being missed or duplicated.

Logporter is implemented as a stateless Kubernetes deployment, designed to be run in an AKS (Azure Kubernetes Service) environment.  Containers will retrieve logs on a periodic schedule from the Atlas API, transform them and post them to an Azure Event Hub.  To synchronize this activity across multiple Atlas orgs, projects and clusters, we leverage a Postgres database.  (Postgres was selected by Wells Fargo as it is readily available in their Azure environment)  Logporter also schedules tasks to handle changes to the underlying Atlas topology such as addition and removal of hosts.  The application also allows for retries of failed runs and other error scenarios.

## Requirements

The following should be in place prior to running/testing Logporter:

- Atlas API keys for the Atlas org/s logs are being pulled from (see Keys section below)
- Access to a Postgres database (see Keys section)
- Access to python 3.9+ (**NB** - this will be created by the Dockerfile)
    - Dependencies (see: Poetry build file `pyproject.toml`)
        - If you run the aks setup, these will be deployed on the container; descriptions of packages and their use follows.
        - `requests` - Handles HTTP calls
        - `python-dotenv` - Supports .env files for secrets
        - `pony` - ORM layer for postgres
        - `psycopg2-binary` - Postgres driver
        - `schedule` - Schedules tasks at intervals
        - `azure-eventhub` - Azure SDK for Event Hub
        - `azure-identity` - Azure SDK for IAM
        - `isodate` - Parsing conveniences for ISO-8601 timestampss

### Keys

Currently, we use .env files to store secrets needed by the application.  For production deployment, we imagine these will be refactored to use a key vault.

.env files should contain the following fields (see also docs/env-template):
- `ORG_KEY_MAP_PATH` - Path to org-key map file on volume.  
- Parameters for the Postgres tracking db
    - `PG_USER`
    - `PG_PASSWORD`
    - `PG_HOST`
    - `PG_DATABASE`
- Params for Azure
    - `AZURE_TENANT_ID`
    - `AZURE_CLIENT_ID`
    - `AZURE_CLIENT_SECRET`
    - `EVENT_HUB_FQ_NS`
    - `EVENT_HUB_NAME`
- Params for Atlas API
    - `ATLAS_PUB_KEY`
    - `ATLAS_PRIV_KEY`

In the .env file, each parameter should be declared as an `export` statement as in the following:
```
export AZURE_TENANT_ID="abcd1234ghij5678"
```
**NB**: Make sure there is no space around the `=` (These are shell commands)

#### Keys and Orgs

It is expected that there will be dozens of Atlas Orgs in the overall Wells Fargo environment.  In the current design, we expect that an Atlas API key pair (public key/private key) will be authorized for each Org.  This mapping is defined in the file pointed to by the `ORG_KEY_MAP_PATH` variable.  This is a plain text file where key pairs are defined on each line, as in the following (see also docs/okm.sample):
```
key123 = orgABC
key234 = orgBCD
```

When processing logs from an org, Logporter will read in an environment file for that key which contains the key pair needed by the Atlas API.  It will look for a file named `<PUB_KEY>.env`.  For example if  the public key is `key123`, it will read from the `key123.env` file.  Thus, a full deployment should have .env files for each key in the mapping file.  

Logporter also relies on a root .env file (this will be specifically called `.env`) to find the mappings, set up the tracking DB and so forth.  The root `.env` file should define all the parameters above _except_ for `ATLAS_PUB_KEY` and `ATLAS_PRIV_KEY`.  

So, when setting up:
- Create a `.env` file with all params except the Atlas params
- For each Atlas Org, _copy_ `.env` to a file called `<KEY>.env` (where KEY is the key mapped to the Org) and add the Atlas parameters specific to that Key/Org
    - Note that all the other parameters will be the same globally

## Deployment
The following steps can be adapted :
- Create container registry:
     - assumes that resource group exists
     - appropriate sku TBD (I used the cheapest for testing)
     - ```
       az acr create --resource-group <RESOURCE-GROUP> --name <CONTAINER-REGISTRY-NAME> --sku Basic
       ```
- Push image to registry
     - this sould be run from project root folder
     - re-run this command if the image changes (e.g. for code changes)
     - ```
       az acr build --registry <CONTAINER-REGISTRY-NAME> --image logporter:latest .
       ```
- Create the AKS cluster
     - Adjust `node-count` as desired 
     - ```
       az aks create --resource-group <RESOURCE-GROUP> --name <AKS-CLUSTER-NAME> --node-count 2 --generate-ssh-keys --attach-acr <CONTAINER-REGISTRY-NAME>
       ``` 
- Attach credentials to `kubectl`
     - ```
       az aks get-credentials --resource-group <RESOURCE-GROUP> --name <AKS-CLUSTER-NAME>
       ``` 
- Deploy the app
     - Modify in place:
         - ```
           kubectl apply -f aks-logporter.yml
           ``` 
     - OR replace with new:
         - ```
           kubectl replace -f aks-logporter.yml
           ``` 
           
After deployment, the first log pulls will occur after 5 minutes.

## How it Works
Every five minutes, the Logporter app will begin its work:
- Reads the "root" environment file (`.env`) to obtain the key-org map
- Iterate over each key/org.  For each:
    - Assure postgres ORM access (set it up if not)
    - If no Nodes (hosts) exist for the org, run the topology discover app to populate known hosts (see section on Topology Discover).  This will create row in the Nodes table for each log type (audit, mongod) for each Atlas host in the org.  It will also create a row for the activity logs for the project the host is part of.
    - Find a Node to update:
        - Queries the ORM layer to find a Node in the Org that Logporter is not currently processing and that was last processed over 10 mintues ago.  The _least_ recently processed Node will be returned.
        - After selecting the Node, the `is_running` field is set to "true" to prevent other pods from processing the same data
        - Will loop over the update query until no Nodes to update (either they are all being processed or were processed less than 10 minutes ago)
    - Pull logs from Atlas for the Node:
         - Reads `<KEY>.env` file to get Atlas connect info
         - Defines "current run" as the time range from the "latest" field for the Node up unitl 5 minutes from the current time
         - Checks for previous failed runs of this Node
         - Merges any failed runs with "current run" to consolidate jobs into one or more contiguous spans.  A Job will be create for each.
         - Run each Job, pulling logs for the time range.  These will be downloaded to the `.dl/` folder in the ephemeral storage of the pod.  This directory is cleaned after each run
    - Transform logs
        - Transformation logic varies by log message type but common flow is:
        - Create an empty doc to hold the transformation
        - Store the entire original message in the `raw` field of the doc
        - Fills in common fields for the log type
        - Calls logtype specific message transformer to extract metadata fields and stores them in the `meta` field
        - Specific schemas are detailed in the Appendix
    - Push transformed logs to Azure Event Hub
        - Azure parameters from `.env` file are used to create an Event Hub client
        - Events are sent in batches to allow for the 1MB size limit
    - Update tracking db
        - If any of the previous 3 steps threw an exception, the job will have stop and been denoted as failed
        - As long as the job completes (pass or fail), the "latest" field for the Node is updated to the end of the time range
        - If the job failed, the time range attempted will be added to the FailedRuns table with a reference to the Node
        - The "is_running" field for the Node will be set to "false", so it can be processed later by other pods

## What Happens If....
### The tracking DB is not available:
-  e.g. postgres is down
- Logporter will not be able to identify a node to process
- The Job will fail and Logporter will move on
- The Job will be retried on next scheduled run
- **NB** - The tracking database must be available for Logporter to run.  It may be worth considering use of a Highly Available postgres service to assure continuity, although it is important to note that no log messages will be lost while the tracking database is unavailable.

### New Nodes (hosts) are added to Atlas
 - Under a variety of conditions (e.g. creation of a replica set, adding nodes to an existing RS, etc), new nodes can be added to Atlas that the tracking db is not yet aware of.
 - To handle this, the Topo Discover app runs at the top of every hour.
 - This app uses the Atlas API to get all projects/hosts in the Org and creates entries for each log type in the Nodes table
      - These newly added Nodes are set with a "latest" time of an hour from current time to account for missing logs between runs 

### The tracking DB is running but it doesn't include the Org
 - This is probably because the hosts haven't been discovered yet.
 - In this case, Logporter will trigger the Topo Discover app to populate the Nodes table and then proceed with the log pull

### Nodes are removed from Atlas
 -  With topology changes like removing replica sets, reducing rs nodes etc., we could have situations where Nodes in the tracking database no longer exist in Atlas
 - To mediate, we run a version of Topo Discover that also prunes nodes from tracking that are no longer present in Atlas.  Currently this pruning is scheduled to occur every 6 hours

### The pod crashes while a Node is processing
 - If a Logporter run does not stop cleanly, it is possible that the Node will still have "is_running" field set to true, putting it in a "zombie" state
     - **NB**- This shuold only occur due to failures at the AKS level and above.  Any exceptions triggered by app itself should bubble up to be logged and allow the processor to move on
 - To mediate, we run the Zombie Hunter app every two hours at 11 minutes and 6 seconds past the hour
 - This fancifully named app simply finds Nodes marked "is_running" whose "latest" field is more than an hour old and sets them to "is_running = False".  This allows the Nodes to be picked up for processing.

### The Atlas API is unreachable
 - An exception will be thrown from the Atlas Client.  Logporter will log the exception and move on to the next Node to process
 - In the tracking, the interval will be added to the FailedNodes table and the Node.latest will be set to the end timestamp
 - The next time Logporter tries to process the Node, it will try to get the failed interval again

### The Azure Event Hub is unreachable
 - An exception will be thrown from the Azure Client. Logporter will log the exception and move on to the next Node
 - In the tracking, the interval will be added to the FailedNodes table and the Node.latest field will be set to the end timestamp
 - The next time Logporter tries to process the Node, it will try to get the failed interval again


## Appendix

### Tracking tables

As postgres was identified as an available database resource in the Wells Fargo Azure environment, we use it to hold a very small tracking database.  All interaction with the db is done through the Pony ORM.  It uses the following tables:

#### orgs table
- id: varchar PK

#### nodes table
- id: varchar PK
- org: varchar FK references orgs(id)
- project: varchar
- latest: timestamp
- is_running: bool

#### failed_runs table
- id: sequence PK
- node_id: varchar FK references nodes(id)
- start_ts: timestamp
- end_ts: timestamp

### Log Message Structure

All messages sent to Event Hub will have the following fields populated:
- log_type: One of [audit, mongod, activity, query]
- log_id: Unique id for the message 
- timestamp: ISO-8601 timestamp of message
- raw: JSON block holding full original log message
- metadata: JSON block holding metadata extracted by the log transformer

#### mongod log message metadata  

- Id: unique id
- Hostname: IP of host
- HostType: Type of host (e.g. Replica Primary or Mongos, etc...)
- Severity: Severity of message (I=Info, W=Warn, E=Error)
- Component: Mongod component (e.g. NETWORK, etc..)
- Message: Short message
- Timestamp: ISO-8601 timestamp of message
- LogTypeId: ID corresponding to message type
- Link: Link to address of where the raw logs will be stored in Azure blob storage

#### mongo query log message metadata

- Id: unique id
- Hostname: IP of host
- HostType: Type of host
- QueryCtx: Connection associated with query
- QueryType: one of [find, insert, update, delete, aggregate]
- QueryNs: Namespace (db + coll) query was run on
- QueryDur: Query execution time (milliseconds)
- Timestamp: ISO-8601 timestamp of message
- Link: Link to address of where the raw logs will be stored in Azure blob storage

#### audit log message metadata

- Id: unique Id
- Hostname: IP of host
- HostType: Type of host
- EventType: Event being audited
- LocalUser: IP + port of local user
- RemoteUser: IP + port of remote user
- Users: Comma-separated list of users accounts involved
- Roles: Comma-separated list of roles held by the users
- Timestamp: ISO-8601 timestamp of message
- Link: Link to address of where the raw logs will be stored in Azure blob storage

#### activity feed message metadata

- Id: unique Id
- Hostname: Name of project
- Severity: Severity level of message (I=Info, W=Warn, etc)
- EventType: Name of event type
- RemoteUser: IP of remote user (if applicable)
- UserKey: Public Atlas API key of user (if applicable)
- Timestamp: ISO-8601 timestamp of message
- Link: Link to address of where the raw logs will be stored in Azure blob storage


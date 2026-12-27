# IntegrateFlow

IntegrateFlow is a fictional workflow API with a working local demo. When a customer signs up, the sample client sends a `user.created` event. The API matches it to a workflow and sends a signed webhook to a local receiver.

[Read the IntegrateFlow documentation](https://portfolio-42.gitbook.io/integrateflow/)

## What the demo verifies

An HTTP `202 Accepted` response tells you that the API accepted the event. How do you know the webhook arrived?

The sample client retrieves the run for the workflow it created, then checks the receiver’s records for the same run and delivery IDs. If a delivery fails or a receipt is missing, the client reports an error.

## Run the demo

Use Python 3.12 and three Bash terminals on Linux, macOS or Windows with WSL. Ports `8000` and `8001` must be available. The sample client includes the local demo key.

You’ll need [integrateflow.zip](https://github.com/Gunkev/integrateflow/releases/download/v2.0.0/integrateflow.zip) and extract the archive. Open the `integrateflow` folder.. Check **Releases → v2.0.0 → Assets** for the download. Extract it and open the folder containing `app.py`, `receiver.py` and `demo.py` in all three terminals.

### Terminal 1 - Start the API

Check that `python3 --version` reports Python 3.12 before creating the environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Wait for `Application startup complete`. Leave this terminal running.

### Terminal 2 - Start the webhook receiver

```bash
source .venv/bin/activate
python -m uvicorn receiver:app --host 127.0.0.1 --port 8001
```

Wait for the same startup message. Leave the receiver running.

### Terminal 3 - Simulate a signup

```bash
source .venv/bin/activate
python demo.py
```

The client prints the run record. A successful run ends with this message:

```text
Onboarding delivery verified.
```

If you see a connection error, check that both servers are running. If the run failed, check the receiver logs in terminal 2 before sending another event.

## Explore the API

Open the [interactive API reference](http://127.0.0.1:8000/docs) while the API is running. Select **Authorize** and enter `demo-key`. Use `GET /v2/workflows` to find the workflow the sample client created through v1.

Release 2.0.0 supports both API versions. For new integrations, submit events to `POST /v2/events` with `event_type`. The sample client uses `POST /v1/events` with `type`. Both versions share workflows and runs.

## Reset the demo

Each execution of `demo.py` adds a workflow. A later signup event can trigger every matching workflow, so you may see several receipts for one event.

Press **Ctrl+C** in terminals 1 and 2 to stop the servers. Restarting the API clears workflows, runs and idempotency keys. Restarting the receiver clears receipts.

Keep both servers on localhost and use synthetic data. The credentials are fixed demo values.

## About this project

IntegrateFlo was created to show how developers can follow an event from submission to delivery, diagnose failures and migrate between API versions.

import hashlib, hmac, json, time, uuid, secrets
import httpx
from typing import Literal, Any
from fastapi import FastAPI, Depends, Request, HTTPException, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title='IntegrateFlow',
    version='2.0.0',
    description='Local documentation demonstration; not a production service.',
    servers=[
        {
            'url': 'http://127.0.0.1:8000',
            'description': 'Local development server',
        }
    ],
)
EventType = Literal['user.created','trial.expired','invoice.paid']
class Trigger(BaseModel):
    type: Literal['event']
    event_name: EventType
class Action(BaseModel):
    type: Literal['webhook']
    url: Literal['http://127.0.0.1:8001/demo/receiver','http://127.0.0.1:8001/demo/failure']
class WorkflowInput(BaseModel):
    name: str = Field(min_length=1)
    trigger: Trigger
    actions: list[Action] = Field(min_length=1)
class Workflow(WorkflowInput):
    id: str
    status: Literal['active'] = 'active'
class Event(BaseModel):
    type: EventType
    data: dict[str, Any]
class Accepted(BaseModel):
    event_id: str
    run_ids: list[str]
class Delivery(BaseModel):
    id: str
    url: str
    status: Literal['delivered','failed']
    attempts: int
class Run(BaseModel):
    id: str
    event_id: str
    workflow_id: str
    status: Literal['completed','failed']
    deliveries: list[Delivery]
class Page(BaseModel):
    data: list[Workflow]
    next_cursor: str | None
class ErrorDetail(BaseModel):
    code: str
    message: str
class Error(BaseModel):
    error: ErrorDetail

def fail(status, code, message):
    raise HTTPException(status, detail={'code':code,'message':message})
@app.exception_handler(StarletteHTTPException)
async def errors(request, exc):
    headers = dict(exc.headers or {})

    if exc.status_code == 401:
        headers.setdefault('WWW-Authenticate', 'Bearer')

    if isinstance(exc.detail, dict) and {
        'code', 'message'
    }.issubset(exc.detail):
        detail = exc.detail
    elif exc.status_code == 400:
        detail = {
            'code': 'invalid_body',
            'message': 'Unable to parse the request body.'
        }
    else:
        detail = {
            'code': 'http_error',
            'message': str(exc.detail)
        }

    return JSONResponse(
        status_code=exc.status_code,
        content={'error': detail},
        headers=headers
    )
@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(status_code=422,content={'error':{'code':'invalid_request','message':'Request does not match the schema.'}})
security=HTTPBearer(auto_error=False)
def auth(credentials: HTTPAuthorizationCredentials | None=Depends(security)):
    if not credentials or not secrets.compare_digest(credentials.credentials,'demo-key'):
        fail(401,'unauthorized','Use the local demo key.')
from fastapi import APIRouter, Header
router=APIRouter(prefix='/v1',dependencies=[Depends(auth)],responses={401:{'model':Error},422:{'model':Error,'description':'Unprocessable Content'}})
workflows={}; runs={}; keys={}; cursors={}; receipts={}
def uid(prefix): return prefix+'_'+uuid.uuid4().hex[:16]
def sign(body, timestamp): return hmac.new(b'demo-secret',str(timestamp).encode()+b'.'+body,hashlib.sha256).hexdigest()
def verify(body, header, now=None):
    try:
        t,s=header.split(','); ts=int(t.removeprefix('t=')); digest=s.removeprefix('v1=')
        return t.startswith('t=') and s.startswith('v1=') and abs((time.time() if now is None else now)-ts)<=300 and hmac.compare_digest(sign(body,ts),digest)
    except (ValueError,TypeError,AttributeError): return False
@router.post('/workflows',status_code=201,response_model=Workflow,responses={400:{'model':Error,'description':'Bad Request'},409:{'model':Error}})
def create(body: WorkflowInput):
    if any(w.name==body.name for w in workflows.values()): fail(409,'duplicate_name','Workflow name already exists.')
    w=Workflow(**body.model_dump(),id=uid('wf')); workflows[w.id]=w; return w
@router.get('/workflows',response_model=Page)
def listing(limit:int=Query(20,ge=1,le=100),cursor:str|None=Query(
        None,
        description="Opaque cursor returned by a previous listing. "
        "Omit for the first page. Empty, unknown, expired or "
        "filter-mismatched cursors return HTTP 422."
    ),event_type:EventType|None=Query(None,description="Filter by workflow trigger event type. Repeat on subsequent pages; new cursors reject filter changes.")):
    if cursor is not None and (cursor not in cursors or cursors[cursor][1] <= time.time()): fail(422,'invalid_cursor','Unknown cursor.')
    record=cursors.get(cursor,(0,0))
    if len(record)==3 and record[2]!=event_type: fail(422,'invalid_cursor','Cursor filter does not match the request.')
    offset=record[0]; values=[w for w in workflows.values() if event_type is None or w.trigger.event_name==event_type]; nxt=None
    if offset+limit<len(values): nxt=uid('cur'); cursors[nxt]=(offset+limit,time.time()+3600,event_type)
    return Page(data=values[offset:offset+limit],next_cursor=nxt)
@router.get('/workflows/{workflow_id}',response_model=Workflow,responses={404:{'model':Error}})
def workflow(workflow_id:str):
    if workflow_id not in workflows: fail(404,'not_found','Workflow not found.')
    return workflows[workflow_id]
@router.post('/events',status_code=202,response_model=Accepted,responses={400:{'model':Error,'description':'Bad Request'},409:{'model':Error}})
def submit(body:Event,idempotency_key:str|None=Header(None,min_length=1,max_length=128)):
    fingerprint=json.dumps(body.model_dump(),sort_keys=True,separators=(',',':'))
    if idempotency_key in keys:
        old,result,expiry=keys[idempotency_key]
        if time.time()<expiry:
            if old!=fingerprint: fail(409,'idempotency_conflict','Key already used with another payload.')
            return result
    event_id=uid('evt'); result=Accepted(event_id=event_id,run_ids=[])
    for w in list(workflows.values()):
        if w.trigger.event_name!=body.type: continue
        rid=uid('run'); deliveries=[]
        for action in w.actions:
            did=uid('dlv'); payload={'delivery_id':did,'event_id':event_id,'run_id':rid,'workflow_id':w.id,'event':body.type,'data':body.data}
            raw=json.dumps(payload,separators=(',',':')).encode(); ts=int(time.time()); header=f't={ts},v1={sign(raw,ts)}'
            ok=False
            for attempt in range(1,5):
                try:
                    response=httpx.post(action.url,content=raw,headers={'Content-Type':'application/json','X-IntegrateFlow-Signature':header},timeout=2,follow_redirects=False,trust_env=False)
                    ok=200<=response.status_code<300
                except httpx.RequestError:
                    ok=False
                if ok: break
            if ok: receipts[did]={'payload':payload,'signature':header,'raw_body':raw.decode()}
            deliveries.append(Delivery(id=did,url=action.url,status='delivered' if ok else 'failed',attempts=attempt))
        runs[rid]=Run(id=rid,event_id=event_id,workflow_id=w.id,status='completed' if all(d.status=='delivered' for d in deliveries) else 'failed',deliveries=deliveries); result.run_ids.append(rid)
    if idempotency_key: keys[idempotency_key]=(fingerprint,result,time.time()+86400)
    return result
@router.get('/runs/{run_id}',response_model=Run,responses={404:{'model':Error}})
def run(run_id:str):
    if run_id not in runs: fail(404,'not_found','Run not found.')
    return runs[run_id]
app.include_router(router)
@app.get('/demo/receipts',include_in_schema=False,dependencies=[Depends(auth)])
def received(): return list(receipts.values())


# V2 uses a consistent event_type field in event submission.
class EventV2(BaseModel):
    model_config = {'extra': 'forbid'}
    event_type: EventType
    data: dict[str, Any]

v2 = APIRouter(prefix='/v2', dependencies=[Depends(auth)], responses={401:{'model':Error},422:{'model':Error,'description':'Unprocessable Content'}})
v2.add_api_route('/workflows', create, methods=['POST'], status_code=201, response_model=Workflow, responses={400:{'model':Error,'description':'Bad Request'},409:{'model':Error}})
v2.add_api_route('/workflows', listing, methods=['GET'], response_model=Page)
v2.add_api_route('/workflows/{workflow_id}', workflow, methods=['GET'], response_model=Workflow, responses={404:{'model':Error}})
v2.add_api_route('/runs/{run_id}', run, methods=['GET'], response_model=Run, responses={404:{'model':Error}})
@v2.post('/events', status_code=202, response_model=Accepted, responses={400:{'model':Error,'description':'Bad Request'},409:{'model':Error}})
def submit_v2(body: EventV2, idempotency_key: str | None = Header(None,min_length=1,max_length=128)):
    return submit(Event(type=body.event_type,data=body.data),idempotency_key)
app.include_router(v2)

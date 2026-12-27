"""Standalone local webhook receiver; deliberately not production storage."""
import hashlib, hmac, json, time
from fastapi import FastAPI, Request, HTTPException
app=FastAPI(title='IntegrateFlow demo receiver')
received={}
def verify_signature(raw:bytes, header:str, now=None)->bool:
    try:
        t,s=header.split(',')
        if not t.startswith('t=') or not s.startswith('v1='): return False
        ts=int(t[2:]); expected=hmac.new(b'demo-secret',str(ts).encode()+b'.'+raw,hashlib.sha256).hexdigest()
        return abs((time.time() if now is None else now)-ts)<=300 and hmac.compare_digest(expected,s[3:])
    except (ValueError,TypeError,AttributeError): return False
@app.post('/demo/receiver')
async def receive(request:Request):
    raw=await request.body()
    if not verify_signature(raw,request.headers.get('X-IntegrateFlow-Signature','')): raise HTTPException(401,'Invalid signature')
    try:
        payload=json.loads(raw); delivery_id=payload['delivery_id']
        if not isinstance(delivery_id,str) or not delivery_id: raise ValueError()
    except (ValueError,KeyError,TypeError): raise HTTPException(400,'Invalid payload')
    duplicate=delivery_id in received
    if not duplicate: received[delivery_id]=payload
    return {'accepted':True,'duplicate':duplicate}
@app.post('/demo/failure')
async def failure(): raise HTTPException(503,'Simulated receiver outage')
@app.get('/demo/receipts')
def receipts(): return list(received.values())

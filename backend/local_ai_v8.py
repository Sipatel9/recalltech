"""RecallTech V8: optional, localhost-only language understanding.

No paid provider. No database rows or credentials are given to the model.
The model is an *untrusted classifier*; only V7's allowlisted canonical queries
are sent to pre-existing read-only business handlers. Both record modes remain
isolated because the record_type is passed unchanged to the trusted handlers.
"""
import json
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen
from dotenv import dotenv_values
from ai_intent_v7 import SYSTEM, safe_canonical

OLLAMA_URL = 'http://127.0.0.1:11434/api/chat'  # fixed loopback only
MODEL_PATTERN = re.compile(r'^(?!.*://)[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,79}$')

def config():
    env = dotenv_values(Path(__file__).with_name('.env'))
    enabled = str(os.environ.get('RECALLTECH_V8_LOCAL_AI_ENABLED',
                                 env.get('RECALLTECH_V8_LOCAL_AI_ENABLED','false'))).strip().lower() in ('true','1','yes')
    model = str(os.environ.get('RECALLTECH_V8_LOCAL_MODEL',
                               env.get('RECALLTECH_V8_LOCAL_MODEL','qwen3:1.7b'))).strip()
    return enabled, model

def classify_local(question, model):
    if not MODEL_PATTERN.fullmatch(model):
        raise ValueError('Invalid local model name')
    # No context, credentials, inventory, customer lists, or sale records sent.
    body = json.dumps({
        'model':model, 'stream':False, 'format':'json', 'think':False,
        'options':{'temperature':0, 'num_predict':180},
        'messages':[{'role':'system','content':SYSTEM},
                    {'role':'user','content':question[:300]}],
    }).encode('utf-8')
    req = Request(OLLAMA_URL, body, headers={'Content-Type':'application/json'}, method='POST')
    with urlopen(req,timeout=12) as response:
        if response.status!=200:
            raise RuntimeError('Local Ollama returned an error')
        raw = response.read(20000)
    data=json.loads(raw)
    return json.loads(data['message']['content'])

def answer_via_local_intent(question,record_type,*,answer_business_question,
                            answer_business_insight,answer_inventory,
                            get_assistant_records,classifier=None,enabled=None):
    if record_type not in ('test','real'):
        return None
    if enabled is None:
        enabled, model = config()
    else:
        _, model = config()
    if not enabled:
        return None
    try:
        mapped=safe_canonical((classifier or (lambda q: classify_local(q,model)))(question))
    except Exception:
        # Ollama not installed/running or malformed output => existing local V7 logic.
        return None
    if mapped is None:
        return None
    metric,canonical=mapped
    if metric == 'clarify':
        return {'answer':'Which information would you like: revenue, gross profit, sales count, stock, customers or sales channels? You can also specify a period.'}
    if metric == 'unsupported':
        return {'answer':'I cannot answer that accurately from the available approved reports yet. I can help with stock, completed sales, revenue, gross profit where purchase costs are known, and all-time rankings. What would you like to check?'}
    if metric == 'unsupported_filtered':
        return {'answer':'That report does not yet support those filters. Ask for an all-time summary or a time-filtered sales, revenue or gross-profit report.'}
    if metric in ('top_products','top_customers','channels','stock_cost','stock_asking'):
        return answer_business_insight(canonical,record_type,get_assistant_records)
    if metric in ('stock_count','reserved_count'):
        return answer_inventory(canonical,record_type,get_assistant_records)
    if metric in ('revenue','gross_profit','sales_count'):
        return answer_business_question(canonical,record_type)
    return None

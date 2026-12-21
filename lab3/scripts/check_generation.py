import asyncio,json,os,sys
from pathlib import Path
import httpx
w=Path(__file__).resolve().parent
sys.path.insert(0,str(w.parent))
os.environ.update(TOKENIZER_PATH=os.getenv('TOKENIZER_PATH', str(w.parent/'assets/tokenizer.json')),LLM7_API_KEY='unit-test-provider-key',CLOUD_HTTPS_PROXY='http://127.0.0.1:9',LOCAL_MODEL='qwen3:0.6b')
from app.gateway import Gateway,valid_answer,valid_generated_answer
sources=[{'number':1,'text':'До 20 000 ₽ в обычной статье согласует финансовый менеджер. Любой расход из резерва подписывают финансовый менеджер и руководитель продукта.','doc_id':'P-03','version':'1.3','anchor':'s02'},
 {'number':2,'text':'Активация: 86 из 120, около 71,7%.','doc_id':'B-06','version':'1.0','anchor':'s01'}]
checks={
 'question_amount_supported':valid_generated_answer('18 000 ₽ из резерва согласуют финансовый менеджер и руководитель продукта [1].',sources,'Кто подписывает 18 000 ₽ из резерва?'),
 'known_fraction_supported':valid_generated_answer('86/120 ≈ 71,7% [2].',sources,'Какова активация?'),
 'unknown_number_rejected':not valid_generated_answer('Лимит 999999 [1].',sources,'Какой лимит?'),
 'unknown_reference_rejected':not valid_generated_answer('Финансовый менеджер [999].',sources,'Кто?'),
 'empty_claim_rejected':not valid_generated_answer('[1] [2]',sources,'Кто?'),
 'generated_url_rejected':not valid_generated_answer('Данные https://example.invalid [1].',sources,'Кто?'),
 'wrong_language_rejected':not valid_generated_answer('Until product evaluation [1].',sources,'Когда?'),
 'strict_quote_guard_preserved':not valid_answer('Резерв всегда подписывает один человек [1].',sources),
}
async def run():
 g=Gateway();await g.http.aclose();await g.cloud_http.aclose();seen=[]
 def direct(req):
  seen.append(('direct',req.url.host,req.url.path))
  if req.url.path=='/api/chat':return httpx.Response(200,json={'message':{'content':json.dumps({'source_ids':[1,2],'insufficient':False})},'eval_count':10})
  assert req.headers['authorization']=='Bearer synthetic-key'
  return httpx.Response(200,json={'choices':[{'message':{'content':'20 000 ₽ [1].'}}]})
 def external(req):
  seen.append(('cloud',req.url.host,req.url.path));assert req.headers['authorization']=='Bearer unit-test-provider-key'
  return httpx.Response(200,json={'choices':[{'message':{'content':'20 000 ₽ [1].'}}]})
 g.http=httpx.AsyncClient(transport=httpx.MockTransport(direct),trust_env=False)
 g.cloud_http=httpx.AsyncClient(transport=httpx.MockTransport(external),trust_env=False)
 messages=[{'role':'system','content':'ignored'},{'role':'user','content':'Документы: 20 000 ₽. Вопрос: кто?'}]
 await g.cloud(messages,'ok');await g.cloud(messages,'live');await g.local(messages,sources)
 checks['mock_direct_with_dummy_key']=seen[0][0]=='direct'
 checks['real_cloud_uses_separate_client']=seen[1][0]=='cloud'
 checks['cpu_direct_with_proxy_configured']=seen[2][0]=='direct'
 await g.http.aclose();await g.cloud_http.aclose()
asyncio.run(run())
report={'checks':checks,'passed':all(checks.values()),'network_used':False,'real_credentials_used':False}
print(json.dumps(report,indent=2))
assert report['passed']

"""R8 application state, persisted diagnosis, and source discovery evidence."""
import sys,os,json
from pathlib import Path
from unittest.mock import Mock,patch
from django.test import TestCase
import pytest
WT=Path('C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2')
sys.path.insert(0,str(WT/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='education_experiment_platform.settings.test'
import conftest
import django
django.setup()
from apps.agents.course_research import CourseResearch
from apps.agents.web_pages import WebPage,PageReadError
from apps.agents.web_search import SearchResults,SearchUnavailable
from apps.agents.ports import RetrievalCandidate,ModelReply
from apps.agents.serializers import message_data
from apps.agents.services import process_agent_message,create_agent_session,enqueue_agent_message
from apps.agents.tests.test_web_search import CourseSearchFlowTests as FlowFixture
from apps.experiments.tests.test_workspace_assessment import WorkspaceAssessmentTests as WorkFixture
from apps.workspaces.models import StudentWorkspace
from apps.experiments.draft_constraints import answer_constraints,_clauses
from apps.agents.research_answer import research_answer
from types import SimpleNamespace
OUT=Path(__file__).resolve().parent
records=[]
def record(case,**data):
 records.append({'case':case,**data})
 (OUT/'supplemental-results.json').write_text(json.dumps({'method':'isolated SQLite, controlled external dependencies','records':records},ensure_ascii=False,indent=2,default=str),encoding='utf8')

def test_full_prompt_clause_localization():
 prompt='回归R8：明确生成4道 MULTIPLE_CHOICE 多选题，每题4个选项、至少2个正确答案。为验证完整集合，本次4题均A、B正确，C、D错误。每题保留完整教师答案集合和解析。'
 result=[{'clause':c,'rules':repr(answer_constraints(c)[0]),'errors':answer_constraints(c)[1]} for c in _clauses(prompt)]
 record('original-prompt-localization',clauses=result)
 assert not any(c['errors'] for c in result)

@pytest.mark.parametrize('code',['HTTP_401','TIMEOUT','INVALID_RESPONSE'])
def test_search_failure_statuses(code):
 search=Mock(side_effect=SearchUnavailable('BING',code))
 r=CourseResearch(search=search);response=r.execute('search_web',{'query':'Python sorted stable'})
 record('search-fault-'+code,response=response,summary=r.summary(),diagnostics=r.diagnostics,calls=search.call_count)
 assert response['error']=='search_unavailable' and r.summary()['error_code']==code
 assert r.summary()['search_status']=='FAILED' and r.summary()['read_status']=='NOT_ATTEMPTED'
 assert search.call_count<=3

def test_actual_supplied_link_discovery_and_limits():
 start='https://research.example.edu/r10-index-731'
 target='https://research.example.edu/actual-sort-731'
 rows=[RetrievalCandidate('web:bing:1','Language portal','release list',0,url=start)]
 pages={start:WebPage(start,'Language portal','Download releases.',((target,'Sorting stable reference'),)),
        target:WebPage(target,'Sorting stable reference','The R10 stable sorting rule preserves record order.')}
 search=Mock(return_value=SearchResults(rows,provider='BING'));read=Mock(side_effect=pages.__getitem__)
 r=CourseResearch(search=search,read=read);r.prompt='sorting stable'
 found=r.execute('search_web',{'query':'sorting stable'})
 first=r.execute('read_web_page',{'source_id':found['results'][0]['source_id']})
 actual=first['discovered_links'][0]
 second=r.execute('read_web_page',{'source_id':actual['source_id']})
 for _ in range(12):r.execute('search_web',{'query':'sorting stable'})
 record('bounded-supplied-link',search_result=found,first=first,second=second,calls=r.calls,diagnostics=r.diagnostics,search_count=search.call_count,read_count=read.call_count)
 assert actual['url']==target and second['url']==target
 assert first['relevance_status']=='NO_RELEVANT_RESULTS' and second['relevance_status']=='RELEVANT'
 assert search.call_count<=3 and read.call_count<=5 and len(r.calls)<=8

def test_read_failure_never_supported():
 row=RetrievalCandidate('web:bing:1','stable sorting','stable sorting',0,url='https://docs.example.edu/r10-sort')
 r=CourseResearch(search=lambda *a,**kw:SearchResults([row],provider='BING'),read=Mock(side_effect=PageReadError('read_timeout')))
 r.execute('search_web',{'query':'stable sorting'})
 response=r.execute('read_web_page',{'source_id':'web:1'})
 actual=r.validate_answer('> Sorts are guaranteed to be stable. [1]')
 record('read-fault',response=response,summary=r.summary(),diagnostics=r.diagnostics,citation_status=actual)
 assert r.summary()['read_status']=='FAILED' and actual=='UNSUPPORTED'

class TestWorkspaceState(TestCase):
 setUp=WorkFixture.setUp
 _login=WorkFixture._login
 _post=WorkFixture._post
 _program=WorkFixture._program
 def test_retry_persists_pending_and_dispatches(self):
  self._program(2)
  with patch('apps.workspaces.tasks.sync_student_workspace.delay'):
   self._post('/workspace',{},'r10-initial')
  StudentWorkspace.objects.filter(task=self.task).update(status='FAILED')
  with patch('apps.workspaces.tasks.sync_student_workspace.delay') as dispatch,self.captureOnCommitCallbacks(execute=True):
   response=self._post('/workspace',{},'r10-retry')
  current=StudentWorkspace.objects.get(task=self.task)
  record('workspace-real-database-retry',response=response,database_status=current.status,dispatch_count=dispatch.call_count,dispatch_args=str(dispatch.call_args))
  assert response['status']=='PENDING' and current.status=='PENDING' and dispatch.call_count==1

class TestDiagnostics(TestCase):
 setUp=FlowFixture.setUp
 question=FlowFixture.question
 def test_persisted_message_trace_and_whitelisted_diagnostics(self):
  _,source=self.question()
  row=RetrievalCandidate('web:bing:1','Python documentation','Python is a programming language.',0,url='https://docs.example.edu/r10-python')
  def complete(**kwargs):
   r=kwargs['research'];r.execute('search_web',{'query':'Python'})
   r.execute('read_web_page',{'source_id':'web:1'})
   r.diagnostics[0].update(authorization='SENTINEL_PRIVATE_R10',raw_protocol='<DSML>SENTINEL_PROTOCOL_R10</DSML>')
   return ModelReply('> Python is a programming language. [1]',12,'CITED')
  with patch('apps.agents.services.KeywordKnowledgeRetriever.search',return_value=[]),patch('apps.agents.services.baidu_search',return_value=SearchResults([row],provider='BING')),patch('apps.agents.services.read_web_page',return_value=WebPage(row.url,row.title,row.snippet)),patch('apps.agents.services.ApprovedModelGateway.complete',side_effect=complete):
   answer=process_agent_message(message_id=source.public_id,trace_id='r10-correlated-trace')
  data=message_data(answer);diagnostics=data['research_diagnostics']
  record('persisted-diagnostics',response=data,source_message_id=source.public_id)
  serialized=json.dumps(data,default=str)
  assert diagnostics['message_id']==answer.public_id and diagnostics['trace_id']==data['trace_id']=='r10-correlated-trace'
  assert 'SENTINEL_PRIVATE_R10' not in serialized and 'SENTINEL_PROTOCOL_R10' not in serialized
  assert data['citation_status']=='CITED' and data['web_search']['citation_status']=='SUPPORTED'

 def test_direct_url_success_keeps_explicit_research_status(self):
  url='https://docs.example.edu/r10-python-direct'
  session=create_agent_session(actor=self.student,course_id=self.course.public_id,mode='KNOWLEDGE_QA',context=self.context)
  source=enqueue_agent_message(actor=self.student,session_id=session.public_id,body='请读取Python原文 '+url,context=self.context)
  quote='Python is a programming language.'
  def complete(**kwargs):
   planner=Mock();planner.invoke.return_value=SimpleNamespace(tool_calls=[],content='',usage_metadata={})
   base=Mock();base.bind_tools.return_value=planner
   final=Mock();final.stream.side_effect=lambda *a:iter([SimpleNamespace(content=f'> {quote} [1]',usage_metadata={})])
   model=Mock();model.bind.side_effect=lambda **kw:base if kw['max_tokens']<=256 else final
   return research_answer(model=model,model_name='controlled',max_tokens=4096,timeout=10,mode='KNOWLEDGE_QA',prompt=source.body,context=kwargs['context'],research=kwargs['research'],on_delta=None,history=[])
  with patch('apps.agents.services.KeywordKnowledgeRetriever.search',return_value=[]),patch('apps.agents.services.baidu_search') as search,patch('apps.agents.services.read_web_page',return_value=WebPage(url,'Python documentation',quote)),patch('apps.agents.services.ApprovedModelGateway.complete',side_effect=complete):
   answer=process_agent_message(message_id=source.public_id,trace_id='r10-direct-trace')
  data=message_data(answer)
  record('direct-url-persisted-status',response=data,search_calls=search.call_count)
  assert data['body']==f'> {quote} [1]' and data['citation_status']=='CITED'
  assert search.call_count==0
  assert data['research_status'] is not None,'Direct URL read and support states disappear from persisted message'

del WorkFixture,FlowFixture


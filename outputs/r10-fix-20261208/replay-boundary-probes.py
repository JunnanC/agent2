"""Controlled local probes only: no network, no model calls, no business writes."""
import json,os,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

out=Path(__file__).resolve().parent
wt=Path('C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2')
sys.path.insert(0,str(wt/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='education_experiment_platform.settings.test'
import conftest
import django
django.setup()
from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.web_pages import WebPage
from apps.agents.web_search import SearchResults
from apps.agents.research_answer import research_answer
from apps.experiments.draft_constraints import answer_constraint,constraint_errors

records=[]
captured=json.loads(Path('C:/Users/GAN45/agent2/outputs/regression-20261208-deployed-r8/evidence-summary.json').read_text(encoding='utf8'))
actual_a,actual_b=captured['search_messages']
rows=[RetrievalCandidate(f'web:bing:{i}',s['title'],s['snippet'][:1200],0,url=s['url']) for i,s in enumerate(actual_a['web_sources'],1)]
pages={s['url']:WebPage(s['url'],s['title'],s['snippet']) for s in actual_a['web_sources']}
replay=CourseResearch(search=lambda *args,**kwargs:SearchResults(rows,provider='BING'),read=pages.__getitem__)
replay.prompt='请实际搜索Python sorted排序稳定性官方文档'
found=replay.execute('search_web',{'query':'Python sorted stability documentation'})
for row in found['results']:replay.execute('read_web_page',{'source_id':row['source_id']})
replay.validate_answer(actual_a['body'])
records.append({'case':'R8_CAPTURED_UNRELATED_REPLAY','expected':'NO_RELEVANT_RESULTS and not SUPPORTED','summary':replay.summary(),'diagnostics':replay.diagnostics,'pass':replay.summary()['relevance_status']=='NO_RELEVANT_RESULTS' and replay.summary()['citation_status']!='SUPPORTED'})

src=actual_b['web_sources'][0];quote='Sorts are guaranteed to be stable. That means that when multiple records have the same key, their original order is preserved.'
def loaded(offset=0):
 r=CourseResearch(citation_offset=offset,read=lambda u:WebPage(u,src['title'],src['snippet']))
 req=r.add_requested_urls('请读取Python sorted排序稳定性 '+src['url'])
 r.execute('read_web_page',{'source_id':req[0]['source_id']})
 return r
for case,body,expected in [
 ('OFFICIAL_VERBATIM_BLOCKQUOTE',f'> {quote} [1]','SUPPORTED'),
 ('SUPPORTED_QUOTE_WITH_NORMAL_SOURCE_LIST',f'> {quote} [1]\n\n来源：\n[1] {src["title"]} — {src["url"]}','SUPPORTED'),
 ('COURSE_ONLY_VERBATIM_QUOTE',f'> {quote} [1]','COURSE_REFERENCE_ALLOWED'),
]:
 r=loaded() if not case.startswith('COURSE_ONLY') else CourseResearch(citation_offset=1)

 if case.startswith('COURSE_ONLY'):
  r.authorize_context([RetrievalCandidate('course:1','排序课程',quote,1)])
 status=r.validate_answer(body)
 records.append({'case':case,'body':body,'expected':expected,'actual':status,'checks':r.citation_checks,'pass':status==expected if expected!='COURSE_REFERENCE_ALLOWED' else status!='UNSUPPORTED'})

prompts=[
 ('R8_EXACT_ORIGINAL_PROMPT', '回归R8：明确生成4道 MULTIPLE_CHOICE 多选题，每题4个选项、至少2个正确答案。为验证完整集合，本次4题均A、B正确，C、D错误。每题保留完整教师答案集合和解析。', {0,1},None),
 ('EXPLICIT_ANSWER_SET','正确答案均为A、B，每题至少两个正确选项。',{0,1},None),
 ('AT_LEAST_ANSWER_COUNT','生成多选，每题至少3个正确答案。',None,3),
 ('NEGATED_GUIDANCE_EXAMPLE','实验指导不要写“正确答案均为A、B”。本次正确选项为A、C。',{0,2},None),
]
for name,purpose,expect_set,expect_min in prompts:
 actual=answer_constraint(purpose)
 draft=SimpleNamespace(questions=[SimpleNamespace(correct_indices=[0,1,3])])
 records.append({'case':name,'prompt':purpose,'expected_set':sorted(expect_set) if expect_set else None,'expected_minimum':expect_min,'parsed_set':sorted(actual[0]) if actual[0] else None,'parsed_exact_count':actual[1],'violations_for_ABD':constraint_errors(draft,purpose),'pass':actual[0]==expect_set and (expect_min is None or bool(constraint_errors(SimpleNamespace(questions=[SimpleNamespace(correct_indices=[0,1])]),purpose)))})

planner=Mock();planner.invoke.return_value=SimpleNamespace(tool_calls=[],content='回答',usage_metadata={'input_tokens':1,'output_tokens':1})
base=Mock();base.bind_tools.return_value=planner
final=Mock();final.stream.side_effect=lambda *args:iter([SimpleNamespace(content=f'> {quote} [1]',usage_metadata={'input_tokens':1,'output_tokens':1})])
model=Mock();model.bind.side_effect=lambda **kw:base if kw['max_tokens']<=256 else final
r=CourseResearch(citation_offset=1,search=Mock(side_effect=AssertionError('network prohibited')))
reply=research_answer(model=model,model_name='controlled',max_tokens=2048,timeout=5,mode='KNOWLEDGE_QA',prompt='根据课程资料解释Python排序稳定性',context=[RetrievalCandidate('course:1','排序课程',quote,1)],research=r,on_delta=None,history=[])
records.append({'case':'COURSE_QUOTATION_ANSWER_INTEGRATION','expected':'legitimate course quotation returned','actual_body':reply.body,'citation_status':reply.citation_status,'final_attempts':final.stream.call_count,'search_calls':r.search.call_count,'pass':quote in reply.body})

result={'method':'LOCAL_CONTROLLED_REPLAY_AND_FUNCTION_INTEGRATION','tested_commit':'f3d23c24dc529727a627a1ad4b5f842113a92291','server_access':False,'model_calls':'MOCKED','real_web_search':False,'records':records}
(out/'boundary-probes-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False,indent=2))

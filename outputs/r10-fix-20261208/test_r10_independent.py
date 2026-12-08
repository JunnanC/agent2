"""Independent R10 cases. Actual Django response bodies are recorded; dependencies mocked."""
import os, sys, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import pytest

WT=Path('C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2')
sys.path.insert(0,str(WT/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='education_experiment_platform.settings.test'
import conftest
import django
django.setup()
from django.conf import settings
from django.test import TestCase
from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.web_pages import WebPage
from apps.agents.research_answer import research_answer
from apps.agents.lab_agent import LabDraft
from apps.experiments.tests.test_direct_experiment import TestDirectExperiment as Fixture
from apps.experiments.draft_constraints import constraint_errors, answer_constraints

OUT=Path(__file__).resolve().parent
RECORDS=[]
QUOTE='Sorts are guaranteed to be stable.'
COURSE='课程原文：稳定排序保持相等关键字的相对次序。'
URL='https://docs.python.org/3/howto/sorting.html'
TITLE='Sorting Techniques — Python documentation'
ORIGINAL='回归R8：明确生成4道 MULTIPLE_CHOICE 多选题，每题4个选项、至少2个正确答案。为验证完整集合，本次4题均A、B正确，C、D错误。每题保留完整教师答案集合和解析。'
def record(case, **data):
    RECORDS.append({'case':case, **data})
    (OUT/'independent-results.json').write_text(json.dumps({'method':'isolated SQLite + controlled model/web','records':RECORDS},ensure_ascii=False,indent=2),encoding='utf8')
def research(course=False,read=True):
    r=CourseResearch(citation_offset=int(course),read=lambda _:WebPage(URL,TITLE,QUOTE))
    r.add_requested_urls('Python sorted stability '+URL)
    if read:r.execute('read_web_page',{'source_id':'web:1'})
    if course:r.authorize_context([RetrievalCandidate('course:authorized','课程讲义',COURSE,1)])
    return r

@pytest.mark.parametrize('case,body,course,read,expected',[
 ('normal-list',f'> {QUOTE} [1]\n\n[1] {TITLE} — {URL}',False,True,'SUPPORTED'),
 ('mixed',f'> {COURSE} [1]\n\n> {QUOTE} [2]\n\n[1] 课程讲义\n[2] {TITLE} — {URL}',True,True,'SUPPORTED'),
 ('mixed-swapped',f'> {COURSE} [2]\n\n> {QUOTE} [1]',True,True,'UNSUPPORTED'),
 ('wrong-number',f'> {QUOTE} [9]',False,True,'UNSUPPORTED'),
 ('fabricated','> Sorts deliberately randomize equal keys. [1]',False,True,'UNSUPPORTED'),
 ('not-read',f'> {QUOTE} [1]',False,False,'UNSUPPORTED'),
 ('unauthorized-course',f'> {COURSE} [2]',False,True,'UNSUPPORTED'),
 ('wrong-metadata',f'> {QUOTE} [1]\n\n[1] Fake title — https://example.org/fake',False,True,'UNSUPPORTED'),
 ('metadata-only',f'[1] {TITLE} — {URL}',False,True,'UNVERIFIED'),
 ('markdown-list',f'> {QUOTE} [1]\n\n[1] [{TITLE}]({URL})',False,True,'SUPPORTED'),
 ('quote-url-same-line',f'> Fabricated stability claim. [1] {TITLE} — {URL}',False,True,'UNSUPPORTED'),
 ('quoted-claim-in-source',f'> {QUOTE} [1]\n\n[1] Fabricated claim {TITLE} — {URL}',False,True,'UNSUPPORTED'),
])
def test_evidence(case,body,course,read,expected):
    r=research(course,read);actual=r.validate_answer(body)
    record('evidence-'+case,body=body,expected=expected,actual=actual,checks=r.citation_checks,summary=r.summary())
    assert actual==expected

@pytest.mark.parametrize('course', [False,True])
def test_final_answer_body_and_stream(course):
    r=research(course)
    context=[RetrievalCandidate('course:authorized','课程讲义',COURSE,1)] if course else []
    body=(f'> {COURSE} [1]\n\n' if course else '')+f'> {QUOTE} [{2 if course else 1}]\n\n[{2 if course else 1}] {TITLE} — {URL}'
    planner=Mock();planner.invoke.return_value=SimpleNamespace(tool_calls=[],content='',usage_metadata={})
    base=Mock();base.bind_tools.return_value=planner
    final=Mock();final.stream.side_effect=lambda *a:iter([SimpleNamespace(content=body,usage_metadata={})])
    model=Mock();model.bind.side_effect=lambda **kw:base if kw['max_tokens']<=256 else final
    deltas=[]
    reply=research_answer(model=model,model_name='controlled',max_tokens=4096,timeout=10,mode='KNOWLEDGE_QA',prompt='解释排序稳定性',context=context,research=r,on_delta=deltas.append,history=[])
    record('answer-mixed' if course else 'answer-web',expected=body,body=reply.body,status=reply.citation_status,deltas=deltas)
    assert reply.body==body and deltas==[body]

def draft(sets,version='first'):
    return LabDraft.model_validate({'guidance':'完成排序练习并记录观察。','report_requirements':'','questions':[
      {'task_type':'MULTIPLE_CHOICE','title':f'排序题{i}-{version}','description':'选择所有正确说法。',
       'options':[f'说法{j}-{version}' for j in range(4)],'correct_indices':indices,'explanation':f'私有解析{i}-{version}'}
      for i,indices in enumerate(sets,1)]})

class TestR10Api(TestCase):
    _login=Fixture._login
    setUp=Fixture.setUp
    def submit(self,case,prompt,sets,expected=200,history=None,corrected=None):
        assert settings.DATABASES['default']['ENGINE']=='django.db.backends.sqlite3'
        first=draft(sets)
        second=draft(corrected or sets,'regenerated')
        with patch('apps.agents.lab_agent.structured_lab_response',side_effect=[first,second]) as model:
            resp=self.teacher.post(self.course_url+'/experiment-designs/suggest',{
              'purpose':prompt,'choice_count':len(sets),'programming_count':0,'history':history or []},
              content_type='application/json',HTTP_IDEMPOTENCY_KEY='r10-'+case,**self.teacher_headers)
        body=resp.json()
        record('api-'+case,prompt=prompt,history=history or [],expected_status=expected,http_status=resp.status_code,
          response=body,model_calls=model.call_count,generated=[first.model_dump(),second.model_dump()])
        assert resp.status_code==expected,body
        if expected==200:
            questions=body['data']['questions']
            target=corrected or sets
            assert [q['correct_option_ids'] for q in questions]==[[str(i) for i in s] for s in target]
            assert all(q['explanation']==f'私有解析{i+1}-'+('regenerated' if corrected else 'first') for i,q in enumerate(questions))
            if corrected:
                assert all(q['title'].endswith('regenerated') and all(o['text'].endswith('regenerated') for o in q['options']) for q in questions)
        return resp,model
    def test_original_four_rejects_abd(self):
        self.submit('original-four-bad',ORIGINAL,[[0,1],[0,1],[0,1],[0,1,3]],409)
    def test_original_four_accepts_ab(self):
        self.submit('original-four-good',ORIGINAL,[[0,1]]*4)
    def test_full_regeneration(self):
        self.submit('regenerate','每题正确答案均为A、B。',[[0,1,3]],corrected=[[0,1]])
    def test_minimum_accepts(self):self.submit('min-good','每题至少3个正确答案。',[[0,1,2]])
    def test_minimum_rejects(self):self.submit('min-bad','每题至少3个正确答案。',[[0,1]],409)
    def test_maximum_accepts(self):self.submit('max-good','每题至多2个正确答案。',[[0,2]])
    def test_maximum_rejects(self):self.submit('max-bad','每题至多2个正确答案。',[[0,1,2]],409)
    def test_exact_accepts(self):self.submit('exact-good','每题恰好3个正确答案。',[[0,1,2]])
    def test_exact_rejects(self):self.submit('exact-bad','每题恰好3个正确答案。',[[0,1]],409)
    def test_negated(self):self.submit('negated','实验指导不要写“正确答案均为A、B”。本次正确选项为A、C。',[[0,2]])
    def test_per_question(self):self.submit('per-question','第1题正确答案为A、C。第2题正确答案为A、B。',[[0,2],[0,1]])
    def test_history_adjust(self):self.submit('history-adjust','更正为A、C。',[[0,2]],history=['每题正确答案为A、B。'])
    def test_local_adjust(self):self.submit('local-adjust','第2题改为A、C。',[[0,1],[0,2]],history=['每题正确答案为A、B。'])
    def test_conflict(self):self.submit('conflict','每题至少3个且至多2个正确答案。',[[0,1]],409)
    def test_ambiguous(self):self.submit('ambiguous','正确答案为A、C。',[[0,2],[0,2]],409)
    def test_negated_comma(self):self.submit('negated-comma','实验指导不要写“正确答案均为A、B”，实际每题正确答案为A、C。',[[0,2]])

def test_original_valid_draft_constraint_result():
    good=draft([[0,1]]*4)
    bad=draft([[0,1]]*3+[[0,1,3]])
    rules,errors=answer_constraints(ORIGINAL)
    record('original-four-rules',prompt=ORIGINAL,rules=repr(rules),parse_errors=errors,good_errors=constraint_errors(good,ORIGINAL),bad_errors=constraint_errors(bad,ORIGINAL))
    assert not constraint_errors(good,ORIGINAL)
    assert constraint_errors(bad,ORIGINAL)

# Imported TestCase supplies fixture methods only; do not collect its suite a second time.
del Fixture

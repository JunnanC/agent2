"""Controlled Django request tests against isolated in-memory SQLite, no server/model."""
import json,os,sys
from pathlib import Path
from unittest.mock import patch

out=Path(__file__).resolve().parent
wt=Path('C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2')
sys.path.insert(0,str(wt/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='education_experiment_platform.settings.test'
import conftest
import django
django.setup()
from django.test import TestCase
from django.test.runner import DiscoverRunner
from apps.experiments.tests.test_direct_experiment import TestDirectExperiment as _Fixture
from apps.agents.lab_agent import LabDraft

records=[]
def draft(indices):
 return LabDraft.model_validate({'guidance':'完成回归R9本地受控排序练习，记录观察过程。','report_requirements':'','questions':[{'task_type':'MULTIPLE_CHOICE','title':'回归R9受控题目','description':'选择全部正确说法。','options':['选项一','选项二','选项三','选项四'],'correct_indices':indices,'explanation':'教师私有解析。'}],'programming_questions':[]})

class R9ConstraintApiTests(TestCase):
 _login=_Fixture._login
 setUp=_Fixture.setUp
 def post_case(self,name,prompt,outputs):
  with patch('apps.agents.lab_agent.structured_lab_response',side_effect=outputs) as model:
   resp=self.teacher.post(self.course_url+'/experiment-designs/suggest',{'purpose':prompt,'choice_count':1,'programming_count':0,'language':''},content_type='application/json',HTTP_IDEMPOTENCY_KEY='local-r9-'+name,**self.teacher_headers)
   record={'case':name,'prompt':prompt,'http_status':resp.status_code,'model_calls':model.call_count,'response':resp.json()}
   records.append(record)
   return resp,model
 def test_r8_same_constraint_wording_rejects_repeated_ABD(self):
  resp,model=self.post_case('original-r8-wording','明确生成1道MULTIPLE_CHOICE多选题，每题4选项、至少2正确。本次均A、B正确，C、D错误。',[draft([0,1,3]),draft([0,1,3])])
  self.assertEqual(resp.status_code,409,'违规ABD不应被返回为成功草稿')
 def test_minimum_three_rejects_two_answers(self):
  resp,model=self.post_case('minimum-three','生成1道多选题，每题4个选项、至少3个正确答案。',[draft([0,1]),draft([0,1])])
  self.assertEqual(resp.status_code,409,'两个答案不足教师明确的至少三个要求')
 def test_negated_guidance_example_does_not_override_actual_AC(self):
  resp,model=self.post_case('negated-example','实验指导不要写“正确答案均为A、B”。本次正确选项为A、C。',[draft([0,2]),draft([0,2])])
  self.assertEqual(resp.status_code,200,'符合实际AC要求的草稿不应按否定示例AB拒绝')
 def test_explicit_AB_retries_and_preserves_full_corrected_answer(self):
  resp,model=self.post_case('positive-explicit-AB','生成1道多选题，正确答案均为A、B。',[draft([0,1,3]),draft([0,1])])
  self.assertEqual(resp.status_code,200)
  self.assertEqual(model.call_count,2)
  self.assertEqual(resp.json()['data']['questions'][0]['correct_option_ids'],['0','1'])

failures=DiscoverRunner(verbosity=2,interactive=False).run_tests(['__main__.R9ConstraintApiTests'])
result={'method':'DJANGO_TEST_CLIENT_IN_MEMORY_SQLITE','commit':'f3d23c24dc529727a627a1ad4b5f842113a92291','server_access':False,'model_calls':'MOCKED','business_database_access':False,'total':4,'failures':failures,'records':records}
(out/'constraint-api-probes-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=False,indent=2))
sys.exit(bool(failures))

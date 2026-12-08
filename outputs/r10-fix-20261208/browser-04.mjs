const task=await taskSpace(64);
const page=task.page('p1');
const cases=['direct-success','direct-failure','direct-unrelated','direct-unsupported','direct-mixed','direct-partial','course-only'];
const results=[];
for(const scenario of cases){
 await page.goto('http://127.0.0.1:5181/?case='+scenario);
 await page.click('loc=role:button[name="课程助手"]');
 await page.fill('loc=role:textbox[name="向助手提问"]','R10 '+scenario);
 await page.click('loc=role:button[name="发送"]');
 const expected={
  'direct-success':'已读取网页资料并结合问题整理回答。',
  'direct-failure':'未能读取网页正文；本次回答没有可核验的网页依据。',
  'direct-unrelated':'未找到与本次问题相关的正文依据；已读取的无关页面不能支持回答。',
  'direct-unsupported':'已读取网页，但本次回答的引用尚未获得正文核验支持。',
  'direct-mixed':'已读取网页资料并结合问题整理回答。',
  'direct-partial':'部分网页读取失败；已核对引用与成功读取的相关正文。',
 }[scenario];
 if(expected) await page.waitForSelector('text="'+expected+'"',{state:'visible',timeout:10000});
 else await page.waitForSelector('text="课程正文：Python是一种编程语言。 [1]"',{state:'visible',timeout:10000});
 const file='C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2/outputs/r10-fix-20261208/browser-'+scenario+'.png';
 await page.screenshot({path:file});
 results.push({scenario,expected:expected??'course-only with no web hint',screenshot:file,snapshot:await page.snapshot()});
}
const fs=await import('node:fs/promises');
await fs.writeFile('C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2/outputs/r10-fix-20261208/browser-results.json',JSON.stringify({url:'127.0.0.1 local Vite',api:'replayed captured Django JSONRenderer responses',actualBackendForCapture:'isolated SQLite TestCase with controlled model/page/dispatch',jsdom:'not used for browser screenshot',cases:results},null,2));
console.log(results.map(x=>({scenario:x.scenario,screenshot:x.screenshot,snapshot:x.snapshot}))); 

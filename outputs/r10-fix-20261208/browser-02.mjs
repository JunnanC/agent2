const task=await taskSpace(64);
const page=task.page('p1');
await page.click('loc=role:button[name="课程助手"]');
await page.waitForSelector('loc=role:textbox[name="向助手提问"]',{state:'visible'});
console.log(await page.snapshot());

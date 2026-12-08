const task=await taskSpace('R10 local persisted response verification');
const page=task.page('p1');
await page.goto('http://127.0.0.1:5181/?case=direct-success');
console.log({taskSpaceId:task.spaceId,page:page.label});
console.log(await page.snapshot());

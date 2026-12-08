const task=await taskSpace(64);
const page=task.page('p1');
console.log(await page.snapshot());

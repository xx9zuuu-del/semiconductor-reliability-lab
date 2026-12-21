const {chromium}=require(require.resolve('playwright',{paths:[require('path').resolve(require('path').dirname(process.execPath),'..')]}));
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs'),os=require('node:os'),cp=require('node:child_process');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'distribution-')),db=path.join(root,'test.sqlite');
const out='outputs/R09/';
fs.mkdirSync(out,{recursive:true});
cp.execFileSync('python',['qa_distribution.py',db],{windowsHide:true});
const server=cp.spawn('python',['app.py','--db',db,'--port','18769'],{windowsHide:true,env:{...process.env,REPORT_NODE:process.execPath},stdio:'inherit'});
(async()=>{
 let browser,p;
 try{
 browser=await chromium.launch({channel:'msedge',headless:true});
 p=await browser.newPage({viewport:{width:1420,height:920}});
 const errors=[];
 p.setDefaultTimeout(5500);
 p.on('pageerror',e=>{errors.push(e.message);console.log(e.message)});
 p.on('dialog',d=>{if(d.type()==='alert'){errors.push(d.message());console.log(d.message())}d.accept()});
 const shot=name=>p.screenshot({path:out+name+'.png',fullPage:true});
 const click=sel=>p.locator(sel).first().click();
 const text=s=>p.getByText(s,{exact:true}).first().click();
 const count=async n=>{await p.waitForFunction(n=>document.querySelectorAll('.distStats tbody tr').length===n,n)};
 const add=async()=>{await click('#addSeries');await p.waitForSelector('#distModel')};
 const clear=async()=>{await text('清空');await p.waitForSelector('.distEmpty')};
 for(let i=0;i<20;i++){try{await p.goto('http://127.0.0.1:18769/');break}catch{await new Promise(r=>setTimeout(r,250))}}
 await click('#openCanvas');await shot('empty');
 await add();
 await p.selectOption('#distParam',{label:'VCESAT'});
 await shot('select');
 await click('#checkNone');await click('.distSource input');
 for(const mode of ['merge','batch']){
  await click('[data-mode='+mode+']');
  assert.equal(await p.locator('.distSource input:checked').count(),1)
 }
 await click('#plotAdd');await count(1);
 assert((await p.innerText('.distStats')).includes('1.49542'));
 await add();await click('#plotAdd');await count(3);await shot('batches');
 assert.equal(await p.locator('.distLegend button').count(),3);
 await click('.distLegend button');assert.equal(await p.locator('.distOff').count(),1);
 await click('.distLegend button');await click('.distStats input[type=checkbox]');
 assert((await p.innerText('.distStats')).includes('差异率'));
 await click('.distName button');await p.fill('#curveName','新批次 A');await click('#curveOK');
 const rect=await p.locator('.distBox canvas').boundingBox();
 await p.mouse.move(rect.x+250,rect.y+100);await p.mouse.down();await p.mouse.move(rect.x+750,rect.y+100);await p.mouse.up();
 await text('恢复范围');
 for(const id of ['hist','raw','means','limits','extra']){await text('显示 ▾');await click('#plot-'+id)}
 await shot('layers');
 for(const id of ['hist','raw','means','limits','extra']){await text('显示 ▾');await click('#plot-'+id)}
 await clear();await add();await p.selectOption('#distParam',{label:'VCESAT'});
 await click('[data-mode=history]');await shot('history-panel');await click('#plotAdd');await count(2);
 assert((await p.innerText('.distStats')).includes('100'));
 assert((await p.innerText('.distStats')).includes('1.50729'));
 await shot('history');
 for(const [sel,file] of [['#savePng','history-HD.png'],['#saveStats','history.xlsx']]){
  await text('导出 ▾');const download=p.waitForEvent('download',{timeout:35000});await click(sel);
  const d=await download;assert(!await d.failure());await d.saveAs(out+file)
 }
 await clear();await add();await p.selectOption('#distParam',{label:'VCESAT'});
 await click('[data-mode=merge]');await click('#plotAdd');await count(1);
 assert((await p.innerText('.distStats')).includes('150'));
 await add();await p.selectOption('#distStage',{label:'高低温100c'});
 await click('[data-mode=merge]');await click('#plotAdd');await count(2);await shot('stages');
 await p.locator('.distX').last().click();await count(1);
 await add();await p.selectOption('#distModel',{index:1});await p.waitForFunction(()=>document.querySelector('#distModel')?.selectedIndex===1&&!!document.querySelector('#distParam'));
 await click('#plotAdd');await count(2);
 assert((await p.innerText('.distStats')).includes('1.50667'));
 await shot('brands');await clear();
 await add();await p.selectOption('#distModel',{index:0});
 await p.waitForFunction(()=>document.querySelectorAll('.distSource').length===3);
 await p.selectOption('#distParam',{label:'VCESAT'});
 await p.selectOption('#distStage',{label:'高低温100c'});
 await click('[data-mode=merge]');await click('#plotAdd');await count(1);
 await add();await p.selectOption('#distModel',{index:1});await p.waitForSelector('#acceptCondition');
 assert(await p.isDisabled('#plotAdd'));await click('#acceptCondition');assert(await p.isEnabled('#plotAdd'));
 await click('.close');await clear();
 await add();await p.selectOption('#distModel',{index:1});
 await p.waitForFunction(()=>document.querySelectorAll('.distSource').length===1);
 await click('#editProfile');await p.fill('#profileBrand','品牌 B-1');
 await click('#saveProfile');await p.waitForSelector('#distModel');
 assert((await p.innerText('#distModel')).includes('品牌 B-1'));
 await p.selectOption('#distModel',{index:0});await p.waitForFunction(()=>document.querySelectorAll('.distSource').length===3);
 await p.selectOption('#distParam',{label:'BVCES'});await click('#plotAdd');await count(3);
 assert((await p.innerText('.distLegend')).includes('定值'));
 await p.setViewportSize({width:1024,height:720});await shot('constant');
 assert.deepEqual(errors,[]);
 console.log('R09 canvas OK')
 }catch(e){if(p)await p.screenshot({path:out+'failure.png'});throw e}
 finally{if(browser)await browser.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1})

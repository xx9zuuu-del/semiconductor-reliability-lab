import fs from 'node:fs/promises';
import {createRequire} from 'node:module';
import {dirname,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
const lib=createRequire(import.meta.url).resolve('@oai/artifact-tool',{paths:[resolve(dirname(process.execPath),'..'),process.cwd()]});
const {Workbook,SpreadsheetFile}=await import(pathToFileURL(lib));
const spec=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
const book=Workbook.create({defaultFont:'Microsoft YaHei'});
const navy='#123559',teal='#087F83';
const tabs=spec.map(s=>book.worksheets.add(s.name));
const lineCount=(v,width)=>String(v??'').split('\n').reduce((n,line)=>
 n+Math.max(1,Math.ceil(line.replace(/[^\x00-\x7f]/g,'##').length/Math.max(1,width-2))),0);
for (const [idx,t] of spec.entries()){
 const sh=tabs[idx],n=t.width.length,m=t.rows.length;
 sh.showGridLines=false;
 sh.printLayout={...sh.printLayout,orientation:'landscape',fitToPage:true,fitToWidth:1,fitToHeight:t.chart?1:0};
 const area=sh.getRangeByIndexes(0,0,m,n+1);
 const row=i=>sh.getRangeByIndexes(i-1,1,1,n);
 area.format.font={name:'Microsoft YaHei',size:10,color:'#173651'};
 area.format.verticalAlignment='center';area.format.rowHeight=14;
 sh.getRange('A1').format.columnWidth=2.83;
 t.width.forEach((w,i)=>sh.getCell(0,i+1).format.columnWidth=w);
 const data=t.rows.map(r=>Array.from({length:n},(_,j)=>{
   const a=r[j];return a?.f ? a.v??'' : typeof a==='string'&&a.startsWith('=')?"'"+a:a??null;
 }));
 sh.getRangeByIndexes(0,1,m,n).values=data;
 row(2).format.rowHeight=31;row(2).format.font={name:'Microsoft YaHei',size:14,bold:true,color:navy};
 row(2).format.borders={bottom:{style:'thin',color:'#91C7CB'}};
 row(3).format.font.color=teal;row(4).format.rowHeight=9;
 for(const i of t.bands){
  const a=row(i);a.format.fill=i===5?navy:teal;
  a.format.font={name:'Microsoft YaHei',bold:true,color:'#FFFFFF',size:10};
  a.format.rowHeight=20;a.format.horizontalAlignment='center';
 }
 for(const [addr,fmt] of Object.entries(t.formats)){
  const r=sh.getRange(addr);r.setNumberFormat(fmt);r.format.horizontalAlignment='right';
 }
 sh.freezePanes.freezeRows(5);
 sh.freezePanes.freezeColumns(4);
   for(const addr of t.merge)sh.mergeCells(addr);
   const total=t.width.reduce((x,y)=>x+y,0);
   row(3).format.wrapText=true;
   row(3).format.rowHeight=Math.min(100,lineCount(t.rows[2][0],total)*17+8);
   row(3).format.font.color='#456274';
   row(4).format.wrapText=true;
   row(4).format.horizontalAlignment='center';
   row(4).format.font={name:'Microsoft YaHei',size:10,bold:true,color:'#FFFFFF'};
   row(5).format.wrapText=true;
   row(5).format.rowHeight=Math.min(120,5+16*Math.max(...t.rows[4].map((v,j)=>lineCount(v,t.width[j]-3))));
   let groupLines=1;
   const body=sh.getRangeByIndexes(5,1,m-5,n);
   body.format.rowHeight=21;
   body.format.horizontalAlignment='center';
   body.format.wrapText=true;
   sh.getRangeByIndexes(5,1,m-5,1).format.font.bold=true;
   for(const [i,[x,w]] of t.groups.entries()){
    const columns=t.width.slice(x-1,x+w-1).reduce((a,b)=>a+b,0);
    groupLines=Math.max(groupLines,lineCount(t.rows[3][x-1],columns));
    sh.getRangeByIndexes(3,x,1,w).format.fill=i%2?'#087F83':navy;
    sh.getRangeByIndexes(4,x,1,w).format.fill=i%2?'#106770':'#244D70';
    if(i%2)sh.getRangeByIndexes(5,x,m-5,w).format.fill='#EFF8F7';
   }
   row(4).format.rowHeight=Math.min(100,groupLines*17+7);
   for(let i=5;i<m;i++){
    const lines=Math.max(1,...t.rows[i].map((v,j)=>typeof v==='string'?lineCount(v,t.width[j]):1));
    if(lines>1)row(i+1).format.rowHeight=Math.min(400,16*lines+5);
   }
   for(const a of t.pending){
    const c=sh.getRange(a);c.format.fill='#FFF1CC';c.format.font.color='#84540D';
   }
   for(const a of t.marked){
    const c=sh.getRange(a);c.format.fill='#FFE3E1';c.format.font.color='#AB2F29';c.format.font.bold=true;
   }
 for(const addr of Object.keys(t.formats))sh.getRange(addr).format.horizontalAlignment='right';
 for(const [i,r] of t.rows.entries())for(const [j,c] of r.entries()){
  if(c?.f)sh.getCell(i,j+1).formulas=[['='+c.f]]
 }
}
book.recalculate();
if(process.env.REPORT_QA){
 console.log((await book.inspect({kind:'table',range:'测量表!B5:K9',maxChars:600,tableMaxRows:4,tableMaxCols:10})).ndjson);
 for(const [i,s] of spec.entries()){
  const pic=await book.render({sheetName:s.name,range:s.name==='测量表'?'A1:T11':'A1:L10',scale:1,format:'png'});
  await fs.writeFile(process.env.REPORT_QA+i+'.png',new Uint8Array(await pic.arrayBuffer()));
 }
}
await (await SpreadsheetFile.exportXlsx(book)).save(process.argv[3]);

'use strict';
// 同一绘制函数用于屏幕和图片，横轴和密度刻度在所有曲线之间共享。
const distributionPlot=(()=>{
 const number=v=>v==null?'—':Number(v.toPrecision(6)).toString();
 const density=(s,x)=>s.sd?Math.exp(-0.5*((x-s.avg)/s.sd)**2)/(Math.sqrt(2*Math.PI)*s.sd):0;
 function ticks(start,end,count){
  const raw=(end-start)/count,power=10**Math.floor(Math.log10(raw));
  const step=([1,2,2.5,5,10].find(v=>v>=raw/power)||10)*power;
  const result=[];
  for(let i=Math.ceil(start/step);i<=Math.floor(end/step)&&result.length<50;i++){
   result.push(Number((i*step).toPrecision(13)));
   if(i+1===i)break
  }
  return result
 }
 function draw(canvas,list,config,zoom,width,height,dpr=1,top=0){
  const c=canvas.getContext('2d');
  canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);
  c.scale(dpr,dpr);c.fillStyle='#fff';c.fillRect(0,0,width,height);
  const left=width<600?54:76,right=width-27,bottom=height-52,upper=top+39;
  const w=right-left,h=bottom-upper;
  const font=(size=13,weight=400)=>{c.font=weight+' '+size+'px "Microsoft YaHei",sans-serif'};
  const line=(x1,y1,x2,y2,color,weight=1,dash=[])=>{
   c.beginPath();c.setLineDash(dash);c.lineWidth=weight;c.strokeStyle=color;
   c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();c.setLineDash([])
  };
  const label=(s,x,y,color='#60778a',align='center')=>{
   c.fillStyle=color;c.textAlign=align;c.textBaseline='middle';c.fillText(s,x,y)
  };
  if(!list.length||w<50||h<40)return;
  if(top){
   font(21,600);label(list[0].alias+' ('+list[0].unit+')',left,28,'#183650','left');
   font(14);
   list.forEach((s,i)=>{
    const y=63+i*25;line(left,y,left+23,y,s.color,3);
    const context=[s.brand,s.name,s.custom&&s.model,s.custom&&s.stage,s.condition].filter(Boolean).join('   ·   ');
    c.fillStyle='#28405c';c.textAlign='left';c.fillText(context,left+32,y,right-left-470);
    label('n = '+s.n+'     μ = '+number(s.avg)+'     s = '+number(s.sd),right,y,'#28405c','right')
   })
  }
  let min=Infinity,max=-Infinity;
  for(const s of list){
   min=Math.min(min,s.lo,s.avg-3.8*(s.sd||0));max=Math.max(max,s.hi,s.avg+3.8*(s.sd||0));
   if(config.limits){min=Math.min(min,s.lower??min);max=Math.max(max,s.upper??max)}
  }
  const pad=(max-min)*.025||Math.abs(max)*.012||.5;
  const [a,b]=zoom||[min-pad,max+pad];
  const x=v=>left+(v-a)/(b-a)*w;
  const inverse=v=>a+(v-left)/w*(b-a);
  const bins=Math.min(45,Math.max(8,Math.ceil(Math.sqrt(Math.max(...list.map(s=>s.n))))));
  const step=(b-a)/bins;
  let peak=0;
  const hist=list.map(s=>{
   const counts=new Array(bins).fill(0);
   if(config.hist){
    for(const v of s.values)if(v>=a&&v<=b)counts[Math.min(bins-1,Math.floor((v-a)/step))]++;
    peak=Math.max(peak,Math.max(...counts)/(s.n*step))
   }
   if(config.normal&&s.sd)peak=Math.max(peak,density(s,Math.max(a,Math.min(s.avg,b))));
   return counts
  });
  const scale=peak>1e-180?peak*1.12:1;
  const y=v=>bottom-h*v/scale;
  font(12);
  if(peak)label('概率密度',left,top+17,'#516c82','left');
  for(const v of ticks(0,scale,5)){
   line(left,y(v),right,y(v),'#e5edf2');
   if(peak)label(number(v),left-10,y(v),undefined,'right')
  }
  for(const v of ticks(a,b,Math.max(2,w/94))){
   line(x(v),upper,x(v),bottom,'#eef3f7');
   label(String(v),x(v),bottom+19)
  }
  font(13,600);label(list[0].alias+' ('+list[0].unit+')',(left+right)/2,bottom+41,'#36556c');
  line(left,bottom,right,bottom,'#bbccd6');
  c.save();c.beginPath();c.rect(left,upper,w,h+1);c.clip();
  if(config.hist)list.forEach((s,i)=>{
   hist[i].forEach((count,j)=>{
    const yy=y(count/(s.n*step));c.fillStyle=s.color+'26';c.strokeStyle=s.color+'88';
    c.fillRect(x(a+j*step),yy,w/bins-1,bottom-yy);c.strokeRect(x(a+j*step),yy,w/bins-1,bottom-yy)
   })
  });
  for(const s of list){
   if(config.normal&&s.sd){
    const curve=new Path2D();
    const px=Array.from({length:Math.ceil(w)+1},(_,j)=>left+j);
    for(let j=-160;j<=160;j++){const v=x(s.avg+s.sd*j/32);if(v>=left&&v<=right)px.push(v)}
    px.sort((l,r)=>l-r);
    for(const v of px)curve.lineTo(v,y(density(s,inverse(v))));
    c.lineWidth=s.base?3.4:2.5;c.strokeStyle=s.color;c.stroke(curve);
    curve.lineTo(right,bottom);curve.lineTo(left,bottom);curve.closePath();
    const gradient=c.createLinearGradient(0,upper,0,bottom);
    gradient.addColorStop(0,s.color+'24');gradient.addColorStop(1,s.color+'03');
    c.fillStyle=gradient;c.fill(curve)
   }
   if(!s.sd||config.means)line(x(s.avg),upper+9,x(s.avg),bottom,s.color,s.sd?1.4:2.5,s.sd?[5,4]:[]);
   if(config.limits){
    for(const v of [s.lower,s.upper])if(v!=null)line(x(v),upper,x(v),bottom,s.color,1.4,[2,3])
   }
   if(config.raw||(!s.sd&&s.n===1)){
    const levels=new Map();
    for(const v of s.values){
     if(v<a||v>b)continue;
     const bin=Math.round(x(v)/6),n=levels.get(bin)||0;
     levels.set(bin,n+1);c.beginPath();c.fillStyle=s.color+'b8';
     c.arc(x(v),bottom-5-(n%Math.max(1,Math.floor(h*.36/6)))*6,2.5,0,Math.PI*2);c.fill()
    }
   }
  }
  c.restore();
  return {left,right,bottom,upper,inverse,step,bins,hist,a,b}
 }
 function mount(box,list,config,zoom,change){
  const canvas=box.querySelector('canvas'),tip=box.querySelector('.distTip'),guide=box.querySelector('.distGuide');
  let geo,start=null;
  const resize=()=>{geo=draw(canvas,list,config,zoom,box.clientWidth,box.clientHeight,window.devicePixelRatio||1)};
  resize();const observer=new ResizeObserver(resize);observer.observe(box);
  const hide=()=>{tip.hidden=true;guide.hidden=true};
  const pointer=e=>Math.min(geo.right,Math.max(geo.left,e.clientX-canvas.getBoundingClientRect().left));
  canvas.onpointerdown=e=>{
   if(!geo||e.button!==0)return;
   start=pointer(e);canvas.setPointerCapture(e.pointerId);hide()
  };
  canvas.onpointermove=e=>{
   if(!geo)return;
   const px=pointer(e),v=geo.inverse(px),bin=Math.max(0,Math.min(geo.bins-1,Math.floor((v-geo.a)/geo.step)));
   guide.hidden=false;
   Object.assign(guide.style,{left:Math.min(start??px,px)+'px',width:(start==null?1:Math.abs(px-start))+'px',
     top:geo.upper+'px',height:geo.bottom-geo.upper+'px',background:start==null?'#91a7b6':'#077b8020'});
   if(start!=null)return;
   tip.hidden=false;
   tip.innerHTML='<b>'+esc(number(v)+' '+list[0].unit)+'</b>'+list.map((s,i)=>{
    const val=!s.sd?'值 '+number(s.avg):config.normal?'密度 '+number(density(s,v)):'';
    const count=config.hist?'　区间 '+geo.hist[i][bin]+' 颗':'';
    const nearest=config.raw?'　最近 '+number(s.values.reduce((n,t)=>Math.abs(t-v)<Math.abs(n-v)?t:n)):'';
    return '<div><i style="background:'+s.color+'"></i>'+esc(s.name+'　'+val+count+nearest)+'</div>'
   }).join('');
   tip.style.left=Math.max(4,px+tip.offsetWidth+18>box.clientWidth?px-tip.offsetWidth-14:px+12)+'px'
  };
  canvas.onpointerleave=()=>{if(start==null)hide()};
  canvas.onpointercancel=()=>{start=null;hide()};
  canvas.onpointerup=e=>{
   if(start==null)return;
   const px=pointer(e),from=start;start=null;hide();
   if(Math.abs(px-from)>12)change([geo.inverse(Math.min(from,px)),geo.inverse(Math.max(from,px))])
  };
  canvas.ondblclick=()=>change(null);
  return observer
 }
 function save(list,config,zoom){
  const canvas=document.createElement('canvas'),top=75+25*list.length;
  draw(canvas,list,config,zoom,1650,top+730,2,top);
  canvas.toBlob(blob=>distribution.download(blob,list[0].alias+'-参数分布.png'))
 }
 return {mount,save,number}
})();

const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const glyph={
 plus:'M12 5v14M5 12h14',x:'M5 5l14 14M19 5 5 19',
 eye:'M2 12Q6 4.5 12 4.5T22 12Q18 19.5 12 19.5T2 12ZM15.2 12a3.2 3.2 0 1 0-6.4 0 3.2 3.2 0 0 0 6.4 0Z',
 moon:'M20.8 14.1A9.3 9.3 0 0 1 9.9 3.2 9.2 9.2 0 1 0 20.8 14.1Z',
 sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2M12 21v2M1 12h2M21 12h2M4 4l1.5 1.5M18.5 18.5 20 20M4 20l1.5-1.5M18.5 5.5 20 4',
 search:'M17.6 10.6a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM15.6 15.6l5 5',
 edit:'M14.4 5.1l4.6 4.5M3.2 20.8l1.1-5.7L16.5 2.9a1.7 1.7 0 0 1 2.4 0L21 5a1.7 1.7 0 0 1 0 2.4L8.9 19.6Z',
 more:'M4.6 12h.1M11.95 12h.1M19.3 12h.1',grip:'M8 5h.1M16 5h.1M8 12h.1M16 12h.1M8 19h.1M16 19h.1',
 reset:'M3 4v6h6M3.5 9a9 9 0 1 1 .4 7',screen:'M4 4h16q1.5 0 1.5 1.5v10Q21.5 17 20 17H4q-1.5 0-1.5-1.5v-10Q2.5 4 4 4ZM12 17v4M8 21h8',
 phone:'M8 2h8q2 0 2 2v16q0 2-2 2H8q-2 0-2-2V4q0-2 2-2ZM11 19h2',
 up:'M5 15l7-7 7 7',down:'M5 9l7 7 7-7',
 off:'M3 3l18 18M9 5a10 10 0 0 1 3-.5c5 0 8.5 4.6 10 7.5l-3 4M6 7l-4 5q4.2 7.5 10 7.5 2.7 0 4.3-1.1M9 10a3.4 3.4 0 0 0 5 5',
 trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
 'arrow-left':'M20 12H4m7-7-7 7 7 7','arrow-right':'M4 12H20m-7-7 7 7-7 7','arrow-up-right':'M5 19 19 5M6 5H19V18'
};
const ico=name=>'<svg class="ic" width="20" height="20" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round"><path d="'+glyph[name]+'"'+(name==='grip'||name==='more'?' style="stroke-width:3.1"':'')+' /></svg>';
$$('[data-icon]').forEach(b=>b.innerHTML=ico(b.dataset.icon));
function landscape(dark){
 const cv=$('#mountains'),g=cv.getContext('2d'),w=cv.width,h=cv.height;
 let k=109;const rand=()=>((k=(k*1664525+1013904223)>>>0)/4294967296);
 g.clearRect(0,0,w,h);
 const sun=g.createRadialGradient(310,286,6,310,286,68);
 sun.addColorStop(0,dark?'#f8f4e7':'#efc794');sun.addColorStop(1,dark?'#e7d3ac':'#edc294');
 g.fillStyle=sun;g.beginPath();g.arc(310,286,63,0,2*Math.PI);g.fill();
 const colors=dark?['#243e4a','#365567','#3b6670','#558481','#6b9a91']:['#dce8e3','#c7dbd4','#a2c8c0','#7faba2','#5e938c'];
 function range(poly,col,alpha){
  let j=0;g.beginPath();g.moveTo(-10,h);
  for(let m=1;m<poly.length;m++){
   const [x0,y0]=poly[m-1],[x1,y1]=poly[m];
   for(let x=x0;x<x1;x++){
    const t=(x-x0)/(x1-x0);
    j=j*.94+(rand()-.5)*4.2;
    const y=y0+(y1-y0)*t+j+4*Math.sin(x/6)+7*Math.sin(x/13);
    g.lineTo(x,y)
   }
  }
  g.lineTo(w,h);g.closePath();const gradient=g.createLinearGradient(0,290,0,910);
  gradient.addColorStop(0,col);gradient.addColorStop(1,col+'36');g.fillStyle=gradient;g.globalAlpha=alpha;g.fill();g.globalAlpha=1
 }
 range([[0,278],[184,366],[320,331],[418,367],[538,281],[620,314],[772,241],[1070,389]],colors[0],.87);
 range([[0,337],[124,375],[204,356],[420,446],[577,388],[702,407],[847,344],[1070,430]],colors[1],.85);
 range([[0,411],[100,450],[179,445],[339,539],[537,480],[722,525],[1070,449]],colors[2],.84);
 range([[0,496],[148,546],[222,601],[401,613],[475,574],[618,614],[1070,576]],colors[3],.81);
 range([[0,585],[112,662],[179,672],[281,730],[528,792],[731,724],[1070,688]],colors[4],.84);
 g.lineWidth=2.4;g.strokeStyle=dark?'#c4dad0':'#4b756e';
 for(const [x,y,s] of [[426,222,14],[475,187,10],[513,209,8]]){
  g.beginPath();g.moveTo(x-s,y-.6*s);g.quadraticCurveTo(x-.2*s,y-.7*s,x,y);g.quadraticCurveTo(x+.45*s,y-.8*s,x+s,y-.8*s);g.stroke()
 }
 const pixels=g.getImageData(0,0,w,h);
 for(let i=0;i<pixels.data.length;i+=4)if(pixels.data[i+3]){
  let noise=(rand()-.5)*16;for(let c=0;c<3;c++)pixels.data[i+c]+=noise
 }
 g.putImageData(pixels,0,0)
}

let dark = matchMedia('(prefers-color-scheme: dark)').matches;
try {
    const preference = localStorage.getItem('jiannan.theme');
    if (preference) dark = preference === 'dark';
} catch {}
function theme() {
    document.documentElement.toggleAttribute('data-dark', dark);
    $('#theme').innerHTML = ico(dark ? 'sun' : 'moon');
    $('#theme').setAttribute('aria-label', dark ? '切换浅色' : '切换深色');
    landscape(dark);
}
$('#theme').onclick = () => {
    dark = !dark;
    theme();
    try { localStorage.setItem('jiannan.theme', dark ? 'dark' : 'light'); } catch {}
};
theme();

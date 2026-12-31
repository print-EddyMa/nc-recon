"""The 30 second launch film: `python3 video/launch/compose_v9.py`, then
`render.py --html composition_v9.html --out picture_v9.mp4 --fps 60`, then `score_v9.py`.

It opens on the home page's own turn and dive (capture_v9_stage.mjs, the site's scene code on a
controlled clock), breaks into the live app on the music's break at 6.0 s, and folds nine app
screens into the logo. Cuts sit on the track's 0.375 s pulse.

Every screen is the current app (capture_v9.mjs). Building views are Swannanoa only (TUNE).
Numbers on screen: 823 buildings read (swannanoa.geojson, footprints with an assessment).
"""
from __future__ import annotations

import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
A = "file://" + os.path.join(HERE, "assets")
OUT = os.path.join(HERE, "build", "composition_v9.html")


def main() -> None:
    with open(os.path.join(ROOT, "site", "assets", "web", "fonts", "archivo-latin-standard-normal.woff2"), "rb") as fh:
        font = "data:font/woff2;base64," + base64.b64encode(fh.read()).decode()
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(TEMPLATE.replace("__FONT__", font).replace("__A__", A))
    print(OUT)


TEMPLATE = r"""<!doctype html><meta charset="utf-8"><style>
@font-face{font-family:Archivo;src:url(__FONT__) format("woff2");font-weight:100 900;font-stretch:62% 125%}
*{box-sizing:border-box}html,body{margin:0;background:#04070A;overflow:hidden}
#f{position:relative;width:1920px;height:1080px;overflow:hidden;background:#04070A;font-family:Archivo;color:#FBF3E2;perspective:2600px}
canvas,.full{position:absolute;inset:0;width:1920px;height:1080px;display:block}
.bg{position:absolute;inset:0}
.plane{position:absolute;left:160px;top:90px;width:1600px;height:900px;border-radius:18px;overflow:hidden;background:#0B0B0A;will-change:transform;backface-visibility:hidden}
.plane img{position:absolute;inset:0;width:100%;height:100%}
.phone{position:absolute;left:0;top:0;width:480px;height:1039px;border-radius:52px;overflow:hidden;background:#0B0B0A;border:9px solid #14130F}
.phone img{width:100%;height:100%;display:block}
.word{position:absolute;white-space:nowrap;font-weight:780;font-stretch:118%;letter-spacing:-.045em;line-height:1}
.word .m{display:inline-block;overflow:hidden;padding:.09em .06em .16em;margin:-.09em -.06em -.16em;vertical-align:top}
.word .m i{display:inline-block;font-style:normal}
.tile{position:absolute;overflow:hidden;background:#FBF3E2;will-change:transform}
.tile img{position:absolute;max-width:none}
.tile b{position:absolute;inset:0;background:#FBF3E2}
</style><div id="f"></div><script>
const A="__A__/v9/",IV="#FBF3E2",INK="#14130F",OR="#FF5A1F",NT="#04070A";
window.DURATION=29.25;
const F=document.getElementById("f"),el=(c,p=F,t="div")=>{const e=document.createElement(t);if(c)e.className=c;p.append(e);return e};
const cl=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),k=(t,a,d)=>cl((t-a)/d),mix=(a,b,x)=>a+(b-a)*x;
const out=x=>1-Math.pow(1-x,4),io=x=>x<.5?8*x**4:1-Math.pow(-2*x+2,4)/2,sm=x=>x*x*(3-2*x),expo=x=>x>=1?1:1-Math.pow(2,-10*x);
const show=(e,v)=>{e.style.visibility=v?"visible":"hidden"};
const pose=(e,{x=0,y=0,s=1,rx=0,ry=0,rz=0})=>{e.style.transform=`translate(${x}px,${y}px) rotateX(${rx}deg) rotateY(${ry}deg) rotateZ(${rz}deg) scale(${s})`};
// ---- layers
const bg=el("bg"),cv=el("",F,"canvas");cv.width=1920;cv.height=1080;const g=cv.getContext("2d");
const loads=[],img=(src,p,c)=>{const i=el(c||"",p,"img");i.src=src;loads.push(i.decode());return i};
const plane=(...n)=>{const p=el("plane");p.pics=n.map(x=>img(A+x+".jpg",p));p.pick=i=>p.pics.forEach((q,j)=>show(q,j===i&&p.on));return p};
const pn=n=>String(n).padStart(4,"0");
const now=plane("now"),review=plane("review"),plan=plane("plan"),packet=plane("export"),county=plane("county");
const typed=[...Array(7)].map((_,i)=>"type_helene/"+pn(i)).concat("open_helene",[...Array(11)].map((_,i)=>"type_floyd/"+pn(i)),"open_floyd",[...Array(10)].map((_,i)=>"type_swan/"+pn(i)));
const search=plane(...typed);
const pre=new Image(),post=new Image();pre.src=A+"../plates/swannanoa_home_pre.jpg";post.src=A+"../plates/swannanoa_home_post.jpg";loads.push(pre.decode(),post.decode());
const phone=el("phone");phone.pics=[0,1,2,3,4].map(i=>img(A+"field_"+i+".jpg",phone,"full"));phone.pics.forEach(i=>{i.style.width="100%";i.style.height="100%"});
// ---- the nine squares of the logo
const T=[["now",.36,.62],["type_helene/0006",.34,.4],["open_helene",.28,.55],["area",.4,.55],["county",.5,.5],["review",.8,.5],["plan",.3,.5],["export",.82,.4],["area",.3,.6]];
const G=[7,36,65];const tiles=T.map(([n,cx,cy],i)=>{const e=el("tile"),m=img(A+n+".jpg",e);e.cx=cx;e.cy=cy;e.m=m;e.c=el("",e,"b");if(i===8)e.c.style.background=OR;return e});
// ---- words: [text, in, out, x, y, size, colour, align]
const W=[
 ["A storm hits",3.75,5.95,960,390,168,IV,"c"],["North Carolina.",4.5,5.95,960,560,168,IV,"c"],
 ["See all of it, live.",6.375,8.95,960,64,132,INK,"c"],
 ["Any storm.",9.0,11.95,96,78,100,INK,"l"],["Any year.",10.125,11.95,726,78,100,INK,"l"],["Any place.",11.25,11.95,1266,78,100,INK,"l"],
 ["Down to one roof.",12.45,13.5,960,452,176,IV,"c"],
 ["Before",13.5,14.25,96,850,170,IV,"l"],["After",14.25,15.0,96,850,170,IV,"l"],
 ["Building by building.",15.375,17.95,92,888,120,IV,"l"],
 ["Uncertain?",18.0,19.45,96,76,104,INK,"l"],["A person decides.",18.375,19.45,770,76,104,INK,"l"],
 ["No signal?",19.5,21.7,110,330,190,INK,"l"],["Still works.",20.25,21.7,110,530,190,IV,"l"],
 ["Response plan.",21.75,22.5,96,846,170,IV,"l"],["FEMA packet.",22.5,23.25,96,56,150,INK,"l"],["County history.",23.25,24.0,96,846,170,IV,"l"],
 ["NC Recon",25.875,99,960,656,150,IV,"c"],["ncrecon.com",26.25,99,960,838,62,IV,"c"],
].map(([t,a,b,x,y,s,c,al])=>{const e=el("word");e.style.cssText=`font-size:${s}px;color:${c};top:${y}px;${al==="c"?"left:0;width:1920px;text-align:center":"left:"+x+"px"}`;
 e.w=t.split(" ").map((q,i)=>{if(i)e.append(" ");const m=el("m",e,"span"),n=el("",m,"i");n.textContent=q;return n});return{e,a,b}});
const count=el("word");count.style.cssText="right:96px;top:806px;font-size:176px;color:"+IV+";font-variant-numeric:tabular-nums";
const countL=el("word");countL.style.cssText="right:104px;top:982px;font-size:36px;letter-spacing:-.01em;font-weight:560;font-stretch:104%;color:"+IV;countL.textContent="read in Swannanoa";
const shade=el("full");shade.style.background="linear-gradient(180deg,rgba(4,7,10,0) 55%,rgba(4,7,10,.82) 100%)";
F.insertBefore(shade,W[0].e);
const flash=el("full");flash.style.background=IV;
// ---- sequences are read from disk as they are needed
const kept=new Map();async function seq(n,i){const u=A+n+"/"+pn(i)+".jpg";if(!kept.has(u)){if(kept.size>12)kept.delete(kept.keys().next().value);const m=new Image();m.src=u;kept.set(u,m.decode().then(()=>m))}return kept.get(u)}
const cover=(m,s=1,a=1,dx=0,dy=0)=>{g.globalAlpha=a;const w=1920*s,h=1080*s;g.drawImage(m,960-w/2+dx,540-h/2+dy,w,h);g.globalAlpha=1};
window.READY=Promise.all(loads);
const on=(p,v)=>{p.on=v;show(p,v)};
window.render=async t=>{
 g.fillStyle=NT;g.fillRect(0,0,1920,1080);
 let ground=NT,canvas=false,dark=false;
 for(const p of[now,review,plan,packet,county,search])on(p,false);show(phone,false);phone.pics.forEach(p=>show(p,false));tiles.forEach(e=>show(e,false));
 for(const p of[now,review,plan,packet,county])p.pick(0);search.pick(-1);
 // 1. the turn, the storm, the state
 if(t<6){canvas=true;cover(await seq("stage",Math.min(367,Math.round(t*60)+8)),1+.05*sm(k(t,5.4,.6)));const q=.5*sm(k(t,3.65,.5));if(q){g.fillStyle="rgba(4,7,10,"+q+")";g.fillRect(0,0,1920,1080)}}
 // 2. the same state, live, in the app
 else if(t<9){ground=IV;on(now,true);now.pick(0);const a=expo(k(t,6,.95)),b=io(k(t,7.5,1.1)),d=t-6;
  pose(now,{x:mix(mix(300,0,a),-300,b),y:mix(mix(70,190,a),285,b),s:mix(mix(1.95,.98,a),1.2,b),rx:mix(0,14,a)*(1-b*.55),ry:mix(0,-9,a)+b*4+d*1.2,rz:mix(0,1.5,a)*(1-b)})}
 // 3. search: a storm, a year, a place
 else if(t<12){ground=IV;on(search,true);let i;
  if(t<10.125)i=t<9.75?Math.min(6,Math.floor((t-9)/.07)):7;
  else if(t<11.25)i=t<10.875?8+Math.min(10,Math.floor((t-10.125)/.05)):19;
  else i=20+Math.min(9,Math.floor((t-11.25)/.05));
  search.pick(i);const wide=i===7||i===19,s0=t<10.125?9:t<11.25?10.125:11.25,a=expo(k(t,s0,.5));
  const q=wide?expo(k(t,i===7?9.75:10.875,.35)):0,go=Math.pow(k(t,11.79,.21),2);
  // close on the box and its answers, then back to see the map answer
  pose(search,{x:mix(mix(420,271,a),0,q)-go*120,y:mix(mix(520,450,a),190,q)+go*380,s:mix(1.62,1.04,q)*(1+go*1.1),ry:-5+(t-s0)*3,rx:6*(1-go),rz:.4})}
 // 4. the fall
 else if(t<13.5){canvas=true;const u=k(t,12,1.5),z=k(t,13.2,.3);cover(await seq("stage",Math.round(mix(428,556,Math.pow(u,1.1)))),1+z*z*1.6);
  if(z>0)cover(pre,mix(.62,1.0,out(z)),sm(cl(z*1.6)))}
 // 5. before, after
 else if(t<15){canvas=true;dark=true;const s=1.0+.075*(t-13.5);cover(pre,s);const x=1920*io(k(t,14.13,.36));
  if(x>0){g.save();g.beginPath();g.rect(0,0,x,1080);g.clip();cover(post,s);g.restore();if(x<1920){g.fillStyle=OR;g.fillRect(x-5,0,10,1080)}}}
 // 6. every building
 else if(t<18){canvas=true;dark=true;const i=Math.min(179,Math.round((t-15)*60)),r=2300*sm(k(t,15.1,1.35));cover(await seq("orbit0",i));
  if(r>0){g.save();g.beginPath();g.arc(1010,520,r,0,7);g.clip();cover(await seq("orbit",i));g.restore();if(r<1900){g.strokeStyle=OR;g.lineWidth=5;g.globalAlpha=1-r/2300;g.beginPath();g.arc(1010,520,r,0,7);g.stroke();g.globalAlpha=1}}}
 // 7. people check
 else if(t<19.5){ground=IV;on(review,true);review.pick(0);const a=expo(k(t,18,.7)),d=t-18;pose(review,{x:mix(1000,110,a)-d*30,y:mix(420,370,a),s:1.35,rx:9,ry:-9+d*3,rz:1})}
 // 8. the phone
 else if(t<21.75){ground=OR;show(phone,true);const a=expo(k(t,19.5,.65)),d=t-19.5;const i=t<19.875?0:t<20.25?1:t<20.625?2:t<21?3:4;show(phone.pics[i],true);
  const tap=[19.875,20.25,20.625,21].reduce((m,q)=>Math.max(m,t>=q?1-k(t,q,.22):0),0);
  pose(phone,{x:1290,y:mix(1150,24,a)-d*4,s:1.0-tap*.022,ry:-16+d*4,rx:4,rz:3-d*.8})}
 // 9. what comes out of it
 else if(t<22.5){dark=true;on(plan,true);plan.pick(0);const a=expo(k(t,21.75,.5)),d=t-21.75;pose(plan,{x:mix(-500,90,a)+d*30,y:20,s:mix(1.7,1.42,a),ry:mix(16,5,a),rx:3})}
 else if(t<23.25){ground=IV;on(packet,true);packet.pick(0);const a=expo(k(t,22.5,.5)),d=t-22.5;pose(packet,{x:mix(300,-560,a)-d*26,y:mix(740,620,a),s:1.95,ry:8-d*5,rx:7})}
 else if(t<24){dark=true;on(county,true);county.pick(0);const a=expo(k(t,23.25,.5)),d=t-23.25;pose(county,{x:-10,y:mix(620,250,a)-d*30,s:1.72,rx:mix(20,5,a)})}
 // 10. nine screens, one mark
 else{const a=io(k(t,24,1.15)),c=io(k(t,25.02,.5)),up=io(k(t,25.6,.55)),U=mix(mix(46,9.4,a),mix(9.4,4.15,up),up?1:0);
  const u=up>0?mix(9.4,4.0,up):mix(46,9.4,a),ox=960-50*u,oy=mix(540,352,up)-50*u+(1-a)*0;
  tiles.forEach((e,i)=>{show(e,true);const last=i===8,x=mix(G[i%3],last?69.2:G[i%3],last?c:0),y=mix(G[Math.floor(i/3)],last?68.4:G[Math.floor(i/3)],last?c:0),w=24*u;
   e.style.width=e.style.height=w+"px";e.style.left=ox+x*u+"px";e.style.top=oy+y*u+"px";e.style.transform=last?`rotate(${19*c}deg)`:"none";
   const h=w*1.06,W2=h*16/9;e.m.style.height=h+"px";e.m.style.width=W2+"px";e.m.style.left=-(W2-w)*e.cx+"px";e.m.style.top=-(h-w)*e.cy+"px";
   e.c.style.opacity=k(t,25.02+i*.035,.16)})}
 bg.style.background=ground;show(cv,canvas);show(shade,dark);
 for(const w of W){const v=t>=w.a&&t<w.b;show(w.e,v);if(!v)continue;w.e.w.forEach((n,i)=>{const p=expo(k(t,w.a+i*.055,.42)),q=w.b<90?Math.pow(k(t,w.b-.13,.13),2):0;n.style.transform=`translateY(${(1-p)*112-q*112}%)`})}
 const cn=t>=15.375&&t<18;show(count,cn);show(countL,cn);if(cn){count.textContent=Math.round(823*out(k(t,15.375,1.3)));countL.style.opacity=k(t,15.5,.3)}
 flash.style.opacity=t>=6&&t<6.14?.9*(1-k(t,6,.14)):0;
};
</script>"""

if __name__ == "__main__":
    main()

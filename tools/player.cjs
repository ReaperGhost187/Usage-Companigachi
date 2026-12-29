// Offline movie player. Run: node tools/player.cjs preview.mp4 preview.html build/cues.json
'use strict';
const chapters = [
  {id:0,label:'Claude 1',x:148,y:119,enter:3,happy:4,tired:6,stress:8,exit:10},
  {id:2,label:'GPT',x:96,y:282,enter:11,happy:12,tired:14,stress:16,exit:18},
  {id:3,label:'X / Grok',x:384,y:282,enter:19,happy:20,tired:22,stress:24,exit:26},
  {id:1,label:'Claude 2',x:332,y:119,enter:27,happy:28,tired:30,stress:32,exit:34},
  {id:4,label:'Gemini',x:240,y:350,enter:35,happy:36,tired:38,stress:40,exit:42},
];
const fs = require('node:fs');
const settingsPNG=fs.readFileSync(require('node:path').join(__dirname,'../docs/settings.png')).toString('base64');
const [movie, out, cuesFile] = process.argv.slice(2);
const cues=JSON.parse(fs.readFileSync(cuesFile || require('node:path').join(__dirname,'../build/cues.json'),'utf8'));
if (!movie || !out || !/\.html?$/i.test(out)) throw Error('node tools/player.cjs movie.mp4 output.html');
for (const [i,c] of chapters.entries()) {
  if (!(c.enter >= (chapters[i-1]?.exit || 0) && c.enter <= c.happy && c.happy < c.tired && c.tired < c.stress && c.stress < c.exit))
    throw Error('Check chapter timing: ' + c.label);
}
const mp4 = fs.readFileSync(movie);
if (mp4.toString('ascii',4,8)!=='ftyp') throw Error('Expected an MP4 movie');
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="dark">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src data:; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>Usage Companigachi | Motion preview</title>
<style>
*{box-sizing:border-box}
:root{font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#f4f6fb;background:#090a0d;--ink:#9da7b6;--edge:#292c34;--cool:#79dfcd;--accent:#d4dce8}
body{margin:0;display:grid;place-items:center;min-height:100vh;min-height:100svh;padding:15px 12px;line-height:1.35;background:radial-gradient(ellipse 65% 79% at 50% 36%,#1d212b 0%,#101218 51%,#090a0d 95%);-webkit-font-smoothing:antialiased}
main{width:min(100%,540px);display:grid;justify-items:center;gap:clamp(11px,2.25svh,26px)}
header,.transport,nav,.moods{display:flex;align-items:center;width:100%}
header{justify-content:space-between;padding:0 5px}
h1,.sample{display:flex;align-items:center;margin:0;gap:9px}
h1{font-size:20px;font-weight:620;letter-spacing:-.56px}
h1 svg{width:27px;color:var(--cool)}
.sample{font-size:13px;color:#b7bfcb;gap:8px}
.sample::before{content:"";width:6px;height:6px;border-radius:50%;background:#f5b76c;box-shadow:0 0 8px #ffa94350}
button,input{margin:0;font:inherit;touch-action:manipulation;cursor:pointer;-webkit-tap-highlight-color:transparent}
button{appearance:none;background:none;color:inherit;border:0;padding:0;font-weight:500;transition:color .16s,background-color .16s,transform .16s}
button:focus-visible,input:focus-visible{outline:2px solid var(--cool);outline-offset:4px}
button:active{transform:scale(.965)}
.puck{width:min(100%,512px,max(245px,calc(100svh - 284px)));padding:clamp(10px,3vw,16px);border-radius:50%;background:linear-gradient(145deg,#686d76 0%,#292d34 22%,#16181d 46%,#090a0e 80%,#343943);box-shadow:inset 0 0 0 1px #a4aec654,inset -2px -4px 8px #0009,0 5px 0 #06070a,0 16px 26px -7px #000b,0 26px 54px -24px #000b;position:relative}
.puck::after{content:"";position:absolute;inset:5px;border-radius:50%;pointer-events:none;box-shadow:inset 0 0 0 1px #ffffff0c,inset 0 0 4px 3px #030407b0}
#dial{position:relative;display:block;isolation:isolate;width:100%;aspect-ratio:1;border-radius:50%;overflow:hidden;box-shadow:0 0 0 2px #000,0 0 0 3px #9399aa33;background:#030407;transition:none}
#dial:active{transform:none}
video,#settings{display:block;width:100%;height:100%;pointer-events:none;clip-path:circle(50%)}
#settings{position:absolute;inset:0}
.panel{width:100%;display:grid;gap:9px;min-width:0}
.transport{display:grid;grid-template-columns:42px 1fr auto 38px;gap:14px;padding:0 3px}
.transport button,.moods button{display:inline-flex;align-items:center;justify-content:center}
svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
#play{width:42px;height:42px;border-radius:50%;color:#0b1014;background:#f0f4f8}
#play svg{fill:currentColor;stroke-width:1.2}
#play[data-playing=true] .triangle,#play[data-playing=false] .bars{display:none}
#replay{height:40px;color:#bdc6d3;border-radius:50%}
output{font-variant-numeric:tabular-nums;color:#a7b1c0;font-size:13px;white-space:nowrap;user-select:none}
output span{color:#eef1f7}
#rail{position:relative;display:grid;align-items:center;min-width:0;height:42px}
#rail::before{content:"";height:4px;position:absolute;inset-inline:0;border-radius:5px;background:linear-gradient(to right,var(--cool) 0 var(--progress,0%),#343944 var(--progress,0%) 100%)}
input[type=range]{position:relative;width:100%;min-width:0;appearance:none;background:transparent;height:100%;border-radius:4px;padding:0}
input::-webkit-slider-thumb{appearance:none;border-radius:50%;background:#e1fffc;width:13px;height:13px;box-shadow:0 1px 6px #04050795}
input::-moz-range-thumb{border:0;border-radius:50%;background:#e1fffc;width:13px;height:13px}
nav{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));border-radius:14px;padding:4px;gap:2px;background:#11141ac9;border:1px solid #ffffff12}
nav button{height:40px;border-radius:10px;color:#a8b1c1;font-size:14px;white-space:nowrap;letter-spacing:-.12px}
nav button[aria-pressed=true]{color:var(--accent);background:#282e39;box-shadow:0 2px 8px #0003,inset 0 0 0 1px #ffffff13}
.helper{min-height:48px;display:grid;align-items:center;justify-items:center}
.helper p{margin:0;color:var(--ink);font-size:14px;text-align:center}
#companion {color:#ffc082;font-weight:550;padding:8px 3px}
#companion:hover{color:#ffe2b3;background:none}
.moods{justify-content:center;gap:9px}
.moods button{font-size:14px;color:#b2bdca;gap:8px;border-radius:22px;padding:0 17px;height:40px;border:1px solid transparent}
.moods button[aria-pressed=true]{color:var(--tone);background:#ffffff09;border-color:#ffffff16}
.moods svg{width:19px;height:19px}
[hidden]{display:none!important}
@media(hover:hover){button:hover:not([aria-pressed=true],#dial,#play){background:#ffffff0b;color:white}#play:hover{background:#baf6ea}}
@media(max-width:500px){
  body{padding:12px 10px}
  main{gap:21px}
  h1{font-size:18px}
  .transport{gap:10px;grid-template-columns:38px 1fr auto 32px}
  #play{width:38px;height:38px}
  nav{grid-template-columns:repeat(3,minmax(0,1fr))}
  nav button{font-size:clamp(12px,3.45vw,14px)}
  .puck{width:min(100%,max(210px,calc(100svh - 337px)))}
  .moods{gap:2px}
  .moods button{padding:0 9px;font-size:13px;gap:5px}
}
@media(max-height:610px) and (min-width:640px){
  main{width:min(100%,990px);grid-template-columns:1fr 1.1fr;grid-template-rows:auto auto;column-gap:4%;row-gap:18px}
  header{grid-column:2;align-self:end}
  .puck{width:min(100%,512px,calc(100svh - 46px));grid-area:1/1/3/2}
  .panel{grid-column:2;align-self:start}
  nav{grid-template-columns:repeat(3,minmax(0,1fr))}
  nav button,.moods button{font-size:12px}.moods button{padding:0 6px}
  .transport{gap:8px}
}
@media(prefers-reduced-motion:reduce){button{transition:none}}
</style>
</head>
<body>
<main>
  <header>
    <h1><svg viewBox="0 0 28 22" aria-hidden="true"><path stroke-width="2.5" d="M1.5 12h5l4-9 5.2 16 4.5-11 2 4h4.3"/></svg>Usage Companigachi</h1>
    <span class="sample">Sample usage</span>
  </header>
  <div class="puck">
    <button id="dial" type="button" aria-label="Open Claude 1. Use the account buttons to view other chapters.">
      <video id="film" muted playsinline loop preload="auto" disablepictureinpicture></video>
      <img id="settings" src="data:image/png;base64,${settingsPNG}" alt="Device settings preview" hidden>
    </button>
  </div>
  <div class="panel">
    <div class="transport">
      <button id="play" type="button" data-playing="false" aria-label="Play">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path class="triangle" d="M7 4.7 19 12 7 19.3Z"/><path class="bars" d="M6.5 5h3.4v14H6.5ZM14.1 5h3.4v14h-3.4Z"/></svg>
      </button>
      <div id="rail"><input id="scrub" type="range" min="0" max="50" step="0.001" value="0" aria-label="Playback position"></div>
      <output><span id="now">0:00</span> / <b id="duration" style="font-weight:400">0:50</b></output>
      <button id="replay" type="button" aria-label="Replay from start" title="Replay from start">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5v5h5M4.35 9.5A8 8 0 1 1 5 16"/></svg>
      </button>
    </div>
    <nav id="chapters" aria-label="Select account"><button type="button" data-id="-1" aria-pressed="true">Overview</button></nav>
    <div class="helper">
      <p id="hint">Tap a gauge for details or <button type="button" id="companion">meet Clawd</button></p>
      <p id="return" hidden>Tap Clawd to return to the overview.</p>
      <p id="settingsHint" hidden>Settings preview only. Tap the screen to return.</p>
      <div class="moods" hidden role="group" aria-label="Jump to mood">
        <button type="button" data-mood="happy" style="--tone:#82e1cb" title="Up to 60% used">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="M8.6 9.3v1M15.4 9.3v1M8 14a4.8 4.8 0 0 0 8 0"/></svg>Happy
        </button>
        <button type="button" data-mood="tired" style="--tone:#f6c585" title="Above 60% and through 85% used">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="M6.5 10q2 1.6 4 0M13.5 10q2 1.6 4 0M10.5 15h3"/></svg>Tired
        </button>
        <button type="button" data-mood="stress" style="--tone:#ff8792" title="Above 85% used">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 2.8a9.4 9.4 0 1 0 7.3 10.5M19 2q-4.9 7 0 7 4.9 0 0-7Z"/><path d="M8.6 9.2v2M14.4 9.2v2M8.5 16q3-3.5 6 0"/></svg>Sweating
        </button>
      </div>
    </div>
  </div>
</main>
<script>
const chapters = ${JSON.stringify(chapters).replaceAll('<','\\u003c')};
const cues = ${JSON.stringify(cues).replaceAll('<','\\u003c')};
const $ = id => document.getElementById(id);
const film = $('film'), scrub = $('scrub'), dial = $('dial'), play = $('play'), nav = $('chapters');
const moods = document.querySelector('.moods'), hint = $('hint');
const byId = n => chapters.find(c => c.id===n);
const clock = t => Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0');
const current = () => chapters.find(c => film.currentTime>=c.enter && film.currentTime<c.exit);
const bonus=()=>film.currentTime>=43 && film.currentTime<48.46;
let lastChapter, lastMood, lastStamp, lastBonus, lastSettings, showSettings=false;
const update = () => {
  const c=current(), t=film.currentTime, d=film.duration || 50, extra=bonus();
  let code=-1;
  for(const [frame,mood] of cues){if(frame>t*30+.001)break;code=mood}
  const m=c&&['happy','tired','stress'][code];
  if (!drag) scrub.value=t;
  $('rail').style.setProperty('--progress',100*Number(scrub.value)/d+'%');
  const stamp=clock(Number(scrub.value));
  if (stamp!==lastStamp){$('now').textContent=stamp;scrub.setAttribute('aria-valuetext',stamp);lastStamp=stamp}
  if (c===lastChapter&&m===lastMood&&lastBonus===extra&&lastSettings===showSettings)return;
  lastChapter=c;lastMood=m;lastBonus=extra;lastSettings=showSettings;
  for (const b of nav.children) b.setAttribute('aria-pressed',!extra&&!showSettings&&Number(b.dataset.id)===(c?.id??-1));
  for (const b of moods.children) b.setAttribute('aria-pressed',b.dataset.mood===m);
  $('settings').hidden=$('settingsHint').hidden=!showSettings;
  moods.hidden=!c||showSettings; hint.hidden=!!c||extra||showSettings; $('return').hidden=!extra||showSettings;
  dial.setAttribute('aria-label',(c||extra||showSettings)?'Back to overview':'Open Claude 1. Use the account buttons to view other chapters.');
};
const go = t => {showSettings=false;film.currentTime=Math.min(film.duration||50, Math.max(0,t));update()};
const start = () => {showSettings=false;update();return film.play().catch(()=>state())};
const state = () => {
  const playing=!film.paused;
  play.dataset.playing=playing;
  play.title=playing?'Pause':'Play';play.setAttribute('aria-label',play.title);
};
const openChapter = id => {
  const c=byId(id);
  go(c?(film.paused?c.happy:c.enter):0);
};
const hues=['#ffb77d','#ff9d85','#89e5d6','#ccc1ff','#92caff'];
let drag=false, resume=false;
for(const c of [...chapters].sort((a,b)=>a.id-b.id)){
  const b=document.createElement('button');
  b.type='button'; b.dataset.id=c.id; b.textContent=c.label; b.style.setProperty('--accent',hues[c.id]);
  nav.appendChild(b);
}
for (const b of nav.children) b.onclick=()=>openChapter(Number(b.dataset.id));
for (const b of moods.children) b.onclick=()=>{const c=current();if(c)go(c[b.dataset.mood])};
$('companion').onclick=()=>go(film.paused?44:43);
dial.onclick = e => {
  if(current()||bonus()||showSettings){openChapter(-1);return}
  if(!e.detail){openChapter(0);return}
  const r=dial.getBoundingClientRect();
  const x=(e.clientX-r.left)*480/r.width,y=(e.clientY-r.top)*480/r.height;
  if(Math.hypot(x-240,y-240)>240)return;
  if(y>=439 && Math.abs(x-240)<=90){film.pause();showSettings=true;update();return}
  if((y<47&&Math.abs(x-240)<=70)||Math.hypot(x-240,y-225)<=53){$('companion').click();return}
  const hit=chapters.find(c=>Math.hypot(x-c.x,y-c.y)<=82);
  if(hit)openChapter(hit.id);
};
play.onclick=()=>film.paused?start():film.pause();
$('replay').onclick=()=>{go(0);start()};
scrub.onpointerdown=e=>{drag=true;resume=!film.paused;film.pause();scrub.setPointerCapture(e.pointerId)};
scrub.oninput=()=>go(Number(scrub.value));
scrub.onlostpointercapture=()=>{drag=false;if(resume)start();resume=false};
document.addEventListener('keydown',e=>{
  if (e.altKey||e.ctrlKey||e.metaKey) return;
  if(e.code==='Space'&&e.target.tagName!=='BUTTON'){e.preventDefault();play.click()}
  if(e.code==='ArrowRight'||e.code==='ArrowLeft'){e.preventDefault();go(film.currentTime+(e.code==='ArrowRight'?1:-1)*(e.shiftKey?1/30:1))}
});
film.onplay=film.onpause=state;
film.onloadedmetadata=()=>{
  scrub.max=film.duration; $('duration').textContent=clock(Math.round(film.duration));
  update();if(!matchMedia('(prefers-reduced-motion: reduce)').matches)start();
};
film.onerror=()=>{moods.hidden=true;hint.hidden=false;hint.textContent='Open this file in a browser with H.264 playback support.'};
film.onseeked=film.ontimeupdate=update;
function tick(){if(!film.paused&&!drag)update();requestAnimationFrame(tick)}
state();update();tick();
</script>
<script>film.src="data:video/mp4;base64,${mp4.toString('base64')}";</script>
</body></html>`;
fs.writeFileSync(out, html);
console.log('Wrote ' + out + ' (' + Buffer.byteLength(html) + ' bytes)');

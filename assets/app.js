(function(){
var prefix=document.body.dataset.prefix||'';
var themeBtn=document.getElementById('themeBtn');
themeBtn.onclick=function(){var t=document.documentElement.dataset.theme==='dark'?'light':'dark';
document.documentElement.dataset.theme=t;try{localStorage.setItem('theme',t)}catch(e){}};
document.getElementById('menuBtn').onclick=function(){document.getElementById('sidebar').classList.toggle('open')};
var groups=document.querySelectorAll('.nav-group');
document.getElementById('expandAll').onclick=function(){groups.forEach(function(g){g.open=true})};
document.getElementById('collapseAll').onclick=function(){groups.forEach(function(g){g.open=false})};
var active=document.querySelector('#sidebar a.active');
if(active)active.scrollIntoView({block:'center'});
// TOC scroll-spy
var tocLinks={};document.querySelectorAll('#toc a').forEach(function(a){tocLinks[a.getAttribute('href').slice(1)]=a});
var heads=[].slice.call(document.querySelectorAll('article h2[id],article h3[id]'));
function spy(){var cur=null;heads.forEach(function(h){if(h.getBoundingClientRect().top<120)cur=h.id});
Object.values(tocLinks).forEach(function(a){a.classList.remove('spy')});
if(cur&&tocLinks[cur])tocLinks[cur].classList.add('spy')}
addEventListener('scroll',spy,{passive:true});spy();
// Search (Ctrl+K or /)
var overlay=document.getElementById('searchOverlay'),input=document.getElementById('searchInput'),
results=document.getElementById('searchResults'),index=null,sel=0,shown=[];
function loadIndex(){if(index)return Promise.resolve(index);
return fetch(prefix+'search-index.json').then(function(r){return r.json()}).then(function(d){index=d;return d})}
function openSearch(){overlay.hidden=false;input.value='';results.innerHTML='';loadIndex().then(function(){run('')});input.focus()}
function closeSearch(){overlay.hidden=true}
document.getElementById('searchBtn').onclick=openSearch;
overlay.addEventListener('click',function(e){if(e.target===overlay)closeSearch()});
document.addEventListener('keydown',function(e){
if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openSearch()}
else if(e.key==='/'&&document.activeElement!==input&&!/INPUT|TEXTAREA/.test(document.activeElement.tagName)){e.preventDefault();openSearch()}
else if(e.key==='Escape')closeSearch();
else if(!overlay.hidden&&e.key==='ArrowDown'){e.preventDefault();sel=Math.min(sel+1,shown.length-1);paint()}
else if(!overlay.hidden&&e.key==='ArrowUp'){e.preventDefault();sel=Math.max(sel-1,0);paint()}
else if(!overlay.hidden&&e.key==='Enter'&&shown[sel]){location.href=prefix+shown[sel].url}});
function run(q){q=q.trim().toLowerCase();
shown=(index||[]).filter(function(p){return !q||(p.title+' '+p.group+' '+p.text).toLowerCase().indexOf(q)>-1}).slice(0,30);
sel=0;paint()}
function paint(){results.innerHTML=shown.map(function(p,i){
return '<a class="'+(i===sel?'sel':'')+'" href="'+prefix+p.url+'">'+p.title+'<small>'+p.group+'</small></a>'}).join('')
||'<a>No matches</a>'}
input.addEventListener('input',function(){run(input.value)});
// Selection toolbar
var bar=document.getElementById('selToolbar');
document.addEventListener('mouseup',function(e){
var selText=String(getSelection()).trim();
if(!selText||bar.contains(e.target)){if(!bar.contains(e.target))bar.hidden=true;return}
bar.hidden=false;bar.style.left=Math.min(e.clientX,innerWidth-240)+'px';bar.style.top=(e.clientY-52)+'px';
bar.dataset.text=selText.slice(0,1500)});
bar.addEventListener('click',function(e){var act=e.target.dataset.act;if(!act)return;
var t=bar.dataset.text||'';
if(act==='copy')navigator.clipboard&&navigator.clipboard.writeText(t);
if(act==='chatgpt')open('https://chatgpt.com/?q='+encodeURIComponent('Explain this: '+t),'_blank');
if(act==='claude')open('https://claude.ai/new?q='+encodeURIComponent('Explain this: '+t),'_blank');
bar.hidden=true});
})();
addEventListener('scroll',()=>{const h=document.documentElement;const p=h.scrollTop/(h.scrollHeight-h.clientHeight||1)*100;const el=document.getElementById('progress');if(el)el.style.width=p+'%'});
// KaTeX auto-render (scripts are deferred; run once both have loaded)
(function(){
function renderMath(){
  if(window.renderMathInElement){
    renderMathInElement(document.body,{
      delimiters:[
        {left:'\\[',right:'\\]',display:true},
        {left:'\\(',right:'\\)',display:false},
        {left:'$$',right:'$$',display:true},
        {left:'$',right:'$',display:false}
      ],
      throwOnError:false,
      ignoredTags:['script','noscript','style','textarea','pre','code','option']
    });
  }else{
    document.body.classList.add('no-katex');
  }
}
if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',function(){setTimeout(renderMath,0)})}
else{setTimeout(renderMath,0)}
})();

// Cross-site navigation (injected on pages built before static nav existed)
(function(){
if(document.querySelector('.site-nav-side'))return;
var CROSS_SITES=[
["AI PM Syllabus","https://atharvagondkar.github.io/ai-pm-syllabus/"],
["AI Engineering Syllabus","https://atharvagondkar.github.io/ai-engineering-syllabus/"],
["System Design Syllabus","https://atharvagondkar.github.io/system-design-syllabus/"],
["AI PM Case Studies","https://atharvagondkar.github.io/ai-pm-case-studies/"],
["PM Case Studies","https://atharvagondkar.github.io/pm-case-studies/"],
["AI Engineering Case Studies","https://atharvagondkar.github.io/ai-engineering-case-studies/"],
["System Design Case Studies","https://atharvagondkar.github.io/system-design-case-studies/"],
["AI Interview Questions","https://atharvagondkar.github.io/ai-interview-questions/"],
["LinkedIn Creators","https://atharvagondkar.github.io/ai-interview-questions/creators-directory.html"]];
var side=document.getElementById('sidebar');if(!side)return;
var nav=document.createElement('nav');nav.className='site-nav site-nav-side';
nav.setAttribute('aria-label','All study sites');
var html='<div class="site-nav-title">All study sites</div><div class="site-nav-links">';
CROSS_SITES.forEach(function(s){
var cur=location.pathname.indexOf('/'+s[1].split('/')[3]+'/')===0 && s[0]!=='LinkedIn Creators';
html+='<a'+(cur?' class="current" aria-current="page"':'')+' href="'+s[1]+'">'+s[0]+'</a>';});
nav.innerHTML=html+'</div>';side.insertBefore(nav,side.firstChild);
})();

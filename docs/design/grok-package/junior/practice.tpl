<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>小橘练习 · 初中选题室</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#edf3f2;color:#15312d;font:16px/1.65 "Microsoft YaHei",sans-serif}main{max-width:620px;margin:auto;background:white;min-height:100vh;padding:22px}header,.row,nav,button{display:flex;align-items:center;justify-content:space-between;gap:8px}header{margin:3px 0 21px}header b{font-size:21px}small{font-size:13px;color:#516866}.lead{display:flex;align-items:center;gap:8px}i{width:27px;height:27px;position:relative;background:#ffab37;border-radius:50%;transform:rotate(12deg)}i:after{content:"";position:absolute;top:-6px;left:13px;background:#21865c;width:13px;height:8px;border-radius:100% 0}nav{padding:4px;background:#eff4f3;border-radius:13px;margin-bottom:14px}select,button{font:inherit;cursor:pointer;color:inherit;border-radius:11px;background:white;border:1px solid #d7e3df;min-height:44px}button{padding:10px 14px;justify-content:center}nav button{border:0;flex:1;font-size:15px;padding:6px;min-height:40px;background:none}nav .active{background:white;color:#006b58;font-weight:bold;box-shadow:0 1px 4px #24473415}select{padding:8px 10px;min-width:0;flex:1}#topic{flex:1.55}.track{background:#e6efeb;height:5px;border-radius:4px;overflow:hidden;margin:11px 0 23px}.track div{background:#008871;height:100%}.pos{margin-top:21px}.pos b{color:#00745e}h2{font-size:21px;line-height:1.65;margin:14px 0 20px}.tag{background:#ddf6ea;border-radius:7px;padding:5px 10px;color:#006952;font-size:13px}#opts button{width:100%;justify-content:start;gap:14px;margin:11px 0;text-align:left;min-height:58px;font-size:17px;border-radius:15px}#opts b{background:#f0f5f4;border-radius:9px;width:31px;text-align:center;flex:none}.selected{background:#eef4ff;border-color:#396ec5;color:#25559c}.right{background:#edfff6;border-color:#008164}.wrong{background:#fff2ed;border-color:#ce4c32}strong{margin-left:auto;font-size:14px}.bottom{margin:22px 0 12px}.bottom button{flex:1}#submit{background:#007b64;color:white;font-weight:bold;flex:1.65}button:disabled{cursor:default}#submit:disabled{background:#c9d8d3;color:#385851}#analysis{background:#f0f8f4;border-radius:12px;padding:15px;margin-top:18px}#analysis b{color:#006653}details{margin:16px 0;font-size:15px}summary{cursor:pointer;color:#006753}#stat{font-variant-numeric:tabular-nums}#star{border:0;padding:0 3px;font-size:14px;color:#00765f}footer{text-align:center;padding-top:10px}
</style><main><header><div class="lead"><i></i><b>小橘练习</b></div><small>初中版 · 待审样题</small></header>
<nav id="grades"></nav><div class="row"><select aria-label="学科" id="sub"></select><select aria-label="知识点" id="topic"></select></div>
<div class="row pos"><b id="progress"></b><small id="stat"></small></div><div class="track"><div id="bar"></div></div>
<div id="quiz"><div class="row"><span class="tag" id="tag"></span><button id="star"></button></div><h2 id="question"></h2><div id="opts"></div><div id="analysis" hidden aria-live="polite"></div><details id="lesson"><summary>知识点速记</summary><div id="note"></div></details></div>
<div class="row bottom"><button id="mistakes">错题重练</button><button id="submit" disabled>提交答案</button></div><footer><small>开发预览 · 记录仅保留在当前页面 · 未经云端复审</small></footer></main>
<script>
const bank=/*BANK*/, $=i=>document.getElementById(i)
let grade=7,subject='数学',topic='',set=[],idx=0,chosen=null,done=false,review=false,total=0,good=0
const wrong=new Set(),fav=new Set(),unique=a=>Array.from(new Set(a))
function subjects(){
 $('grades').replaceChildren(...[7,8,9].map((g,i)=>{let e=document.createElement('button');e.textContent='七八九'[i]+'年级';e.className=g===grade?'active':'';e.onclick=()=>{grade=g;subjects()};return e}))
 let a=unique(bank.filter(x=>x.grade===grade).map(x=>x.subject));if(!a.includes(subject))subject='数学'
 $('sub').replaceChildren(...a.map(s=>new Option(s,s,false,s===subject)));topics()
}
function topics(){
 topic='';$('topic').replaceChildren(new Option('全部知识点',''),...unique(bank.filter(x=>x.grade===grade&&x.subject===subject).map(x=>x.topic)).map(s=>new Option(s,s)));start(false)
}
$('sub').onchange=e=>{subject=e.target.value;topics()};$('topic').onchange=e=>{topic=e.target.value;start(false)}
function start(mode){review=mode;idx=0;set=bank.filter(x=>x.grade===grade&&x.subject===subject&&(!topic||topic===x.topic)&&(!review||wrong.has(x.id))).sort((a,b)=>(a.variant||0)-(b.variant||0));render()}
function info(){
 let n=bank.filter(x=>x.grade===grade&&x.subject===subject&&(!topic||topic===x.topic)&&wrong.has(x.id)).length
 $('mistakes').textContent=review?'返回练习':'重练错题 ('+n+')';$('mistakes').disabled=!review&&!n
 $('stat').textContent='本次答对 '+good+' / '+total
 $('bar').style.width=Math.min(100,(idx+Number(done))*100/Math.max(1,set.length))+'%'
}
function render(){
 let q=set[idx];done=false;chosen=null;info();$('quiz').hidden=!q;$('submit').disabled=!!q;$('lesson').open=false;$('analysis').hidden=true
 $('submit').textContent=q?'提交答案':'重新练习';$('progress').textContent=q?(review?'错题 ':'单选 ')+(idx+1)+' / '+set.length:'本组已完成'
 if(!q)return
 $('tag').textContent=q.topic;$('question').textContent=q.prompt;$('note').textContent=q.studyNote
 function star(){$('star').textContent=fav.has(q.id)?'★ 已收藏':'☆ 收藏'}
 star();$('star').onclick=()=>{fav.has(q.id)?fav.delete(q.id):fav.add(q.id);star()}
 $('opts').replaceChildren(...q.choices.map((o,i)=>{let b=document.createElement('button'),l=document.createElement('b');l.textContent='ABCD'[i];b.append(l,document.createTextNode(o.text));b.onclick=()=>{if(done)return;chosen=o.id;for(let z of $('opts').children)z.className=z===b?'selected':'';$('submit').disabled=false};return b}));window.scrollTo(0,0)
}
$('mistakes').onclick=()=>start(!review)
$('submit').onclick=()=>{
 let q=set[idx];if(!q)return start(false);if(done){idx++;return render()}
 if(chosen===null)return;done=true;total++;let ok=chosen===q.answer
 if(ok){good++;wrong.delete(q.id)}else wrong.add(q.id)
 Array.from($('opts').children).forEach((b,i)=>{b.disabled=true;let id=q.choices[i].id;if(id===q.answer||id===chosen){b.className=id===q.answer?'right':'wrong';let l=document.createElement('strong');l.textContent=id===q.answer?'✓ 正确':'× 误选';b.append(l)}})
 let t=document.createElement('b');t.textContent=ok?'答对了':'已加入错题本';$('analysis').hidden=false;$('analysis').replaceChildren(t,document.createElement('br'),document.createTextNode(q.explanation))
 $('submit').textContent=idx===set.length-1?'完成本组':'下一题';info();$('submit').scrollIntoView({block:'nearest'})
}
subjects()
</script></html>

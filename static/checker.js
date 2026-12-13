(function(){
var S=JSON.parse(document.getElementById('seg-data').textContent),N=S.length,F=1.25,K='ymw-done-v1',KS='ymw-set-v1';
var $=function(id){return document.getElementById(id)};
var done={},st={start:0,dir:1,pace:15};
try{(JSON.parse(localStorage.getItem(K)||'[]')).forEach(function(k){done[k]=1})}catch(e){}
try{var o=JSON.parse(localStorage.getItem(KS)||'{}');for(var k in o)st[k]=o[k]}catch(e){}
function save(){try{localStorage.setItem(K,JSON.stringify(Object.keys(done).map(Number)));localStorage.setItem(KS,JSON.stringify(st))}catch(e){}}
function fm(m){m=Math.round(m);var h=Math.floor(m/60),r=m%60;return h?h+'時間'+(r?r+'分':''):r+'分'}
function segs(){var a=[];for(var n=0;n<N;n++){var from=((st.start+st.dir*n)%N+N)%N,to=((from+st.dir)%N+N)%N,key=st.dir===1?from:to;a.push({from:from,to:to,key:key,km:S[key].km})}return a}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
$('start').innerHTML='';S.forEach(function(s,i){var o=el('option',null,s.name);o.value=i;$('start').appendChild(o)});
$('start').value=st.start;$('dir').value=String(st.dir);$('pace').value=st.pace;
function render(){
 var a=segs(),pace=+st.pace||15,tot=0,dk=0,dkm=0,ul=$('clist');ul.innerHTML='';
 a.forEach(function(g,n){var w=g.km*F;tot+=w;var d=!!done[g.key];if(d){dk++;dkm+=w}
  var li=el('li',d?'done':''),cb=el('input');cb.type='checkbox';cb.checked=d;cb.dataset.k=g.key;cb.id='c'+g.key;
  var lab=el('label');lab.htmlFor=cb.id;var link=el('a',null,(n+1)+'. '+S[g.from].name+' → '+S[g.to].name);link.href=S[g.key].path;lab.appendChild(link);
  li.appendChild(cb);li.appendChild(lab);li.appendChild(el('span','t',w.toFixed(1)+'km・'+fm(w*pace)));ul.appendChild(li)});
 $('pTxt').textContent=dk+' / '+N+' 区間';$('pBar').style.width=(dk/N*100)+'%';
 $('pRest').textContent=dk===N?'一周達成です。おつかれさまでした！':'残り 約'+(tot-dkm).toFixed(1)+'km・歩いて約'+fm((tot-dkm)*pace);
}
$('clist').addEventListener('change',function(e){var k=e.target.dataset.k;if(k==null)return;if(e.target.checked)done[k]=1;else delete done[k];save();render()});
$('start').addEventListener('change',function(e){st.start=+e.target.value;save();render()});
$('dir').addEventListener('change',function(e){st.dir=+e.target.value;save();render()});
$('pace').addEventListener('change',function(e){var v=+e.target.value;if(v>=5&&v<=30){st.pace=v;save();render()}});
$('reset').addEventListener('click',function(){var b=$('reset');if(b.dataset.c){done={};save();render();b.textContent='記録を消す';delete b.dataset.c}else{b.dataset.c=1;b.textContent='本当に消しますか？もう一度押すと消えます'}});
render();
})();

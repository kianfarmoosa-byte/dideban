'use strict';
document.addEventListener('change',async(e)=>{if(e.target.id!=='batchfile')return;const f=e.target.files[0];if(!f)return;if(f.size>1500000){alert('فایل بزرگ‌تر از ۱٫۵ مگابایت است؛ آن را کوچک‌تر کن.');return;}const form=e.target.closest('form');try{form.elements.batch.value=await f.text();const fmt=form.elements.fmt;if(fmt){const ext=f.name.split('.').pop().toLowerCase();if(['json','csv','tsv'].includes(ext))fmt.value=ext;}}catch(_){alert('فایل خوانده نشد.');}});

/* Telegram extraction job: poll the status endpoint and refresh when finished. */
(function(){
  var el=document.getElementById('tgjob');
  if(!el||el.getAttribute('data-running')!=='1')return;
  var bar=el.querySelector('.bar span'),line=el.querySelector('p');
  function tick(){
    fetch(el.getAttribute('data-url'),{cache:'no-store'}).then(function(r){return r.json();}).then(function(s){
      if(!s){setTimeout(tick,3000);return;}
      var total=s.total||1,pct=Math.min(100,Math.round(100*(s.done||0)/total));
      if(bar)bar.style.width=pct+'%';
      if(line)line.textContent='کار #'+s.id+' — '+s.state+' — '+(s.done||0)+' از '+s.total+' کانال · پست تازه: '+(s.new_posts||0);
      if(s.state==='running'){setTimeout(tick,2500);}else{location.reload();}
    }).catch(function(){setTimeout(tick,4000);});
  }
  setTimeout(tick,1500);
})();

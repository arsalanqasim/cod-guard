const $=id=>document.getElementById(id)
const pad=n=>String(n).padStart(2,'0'), clock=s=>Math.floor(s/60)+':'+pad(s%60)
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
let index=0,elapsed=0,last=0,paused=false,frame=0,events=[],vote='',branch='',playingBefore=false
const modal=$('modal'),main=$('main')
function setPause(value){
 paused=value
 main.classList.toggle('pause',paused)
 $('pause').textContent=paused?'Resume':'Pause'
 last=performance.now()
}
function addBubble(m,t){
 const [at,role,mine,body]=m,thread=$(role?'assistant':'buyer')
 thread.querySelector('.typing')?.remove()
 const el=document.createElement('div')
 el.className='bubble'+(mine?' mine':'')
 const start={whatsapp:0,muse:2,approved:5,rejected:5,voice:0}[t]
 el.innerHTML=body+(role?'':'<span class="stamp">10:'+pad(body===ask?14:12+start+Math.floor(at/5))+(mine?' <b>✓✓</b>':'')+'</span>')
 thread.append(el)
 thread.scrollTop=thread.scrollHeight
 if(role&&!mine&&!reduced.matches&&!main.classList.contains('still')){
  el.classList.add('stream')
 }
}
function schedule(t){
 events=[]
 main.querySelectorAll('[data-at]').forEach(e=>events.push([+e.dataset.at,()=>e.classList.add('in')]))
 for(const m of chats[t]||[]){
  const [at,role,mine]=m
  if(at>=1.5)events.push([at-1,()=>{
   const thread=$(role?'assistant':'buyer')
   thread.insertAdjacentHTML('beforeend','<div class="bubble typing '+(mine?'mine':'')+'">•••</div>')
   thread.scrollTop=thread.scrollHeight
  }])
  events.push([at,()=>addBubble(m,t)])
 }
 if(t==='muse')events.push([10,()=>{$('approve').disabled=false;$('reject').disabled=false}])
 events.sort((a,b)=>a[0]-b[0])
}
function tick(now){
 if(!paused){
  elapsed+=Math.max(0,now-last)/1000
  while(events.length&&events[0][0]<=elapsed)events.shift()[1]()
 }
 last=now
 if(events.length||elapsed<3.2||main.getAnimations({subtree:true}).some(x=>x.playState==='running'))frame=requestAnimationFrame(tick)
 else{$('pause').disabled=true;$('pause').textContent='Complete'}
}
function finish(){
 cancelAnimationFrame(frame)
 main.classList.add('still')
 elapsed=100
 while(events.length)events.shift()[1]()
 $('pause').disabled=true;$('pause').textContent='Complete'
}
function render(i,variant=''){
 cancelAnimationFrame(frame)
 index=i;branch=variant
 const [name,sec,title,desc,tone,visual,caption,topic,notes,chat]=scenes[i]
 const t=variant||chat
 let actions=''
 if(i===1)actions=button('store','Open store setup')
 if(i===2)actions=button('vote','Ship now','Ship now')+button('vote','Verify first','Verify first')
 if(i===3)actions=(vote?'<b>Panel vote · '+vote+'</b>':'')+button('ahmed','Try Ahmed’s order')
 if(i===5)actions=button('zoom','Inspect delivery log','deliverylog')
 if(i===6)actions=variant==='rejected'?button('restore','Review another draft'): '<button data-do="approve" class="primary" id="approve" disabled>Approve reply</button><button data-do="reject" id="reject" disabled>Reject</button>'
 if(i===8)actions=button('call','Try the Urdu call')
 if(i===10)actions=button('outcomes','Try a different outcome')
 if(i===11)actions=button('case','Open private case')
 if(i===12)actions=button('audit','Inspect a loss audit')
 if(i===17)actions='<div class="billproof"><strong>PKR 100</strong> extra freight spotted on one sample bill</div>'
 $('chapter').textContent='☰  '+pad(i+1)+' / '+scenes.length+'   '+name
 main.className=''
 main.innerHTML='<section class="copy"><div class="kicker">'+name+' &nbsp; · &nbsp; '+clock(sec)+'</div><h1 tabindex="-1">'+(variant?'The draft stays unsent':title)+'</h1><p>'+(variant?'The merchant rejected the proposed message. Return to the draft to try the approval path.':desc)+'</p><div class="actions">'+actions+'</div>'+button('dive','Explore deeper &nbsp; ↗',topic,'dive')+'</section><figure class="stage scene-'+i+' '+tone+'">'+visual()+'<figcaption>'+caption+'</figcaption></figure>'
 $('time').textContent='Offline demo · '+clock(scenes.slice(i).reduce((s,x)=>s+x[1],0))+' planned from here'
 $('progress').innerHTML=scenes.map((s,k)=>'<button tabindex="-1" data-do="go" data-value="'+k+'" class="'+(k<i?'done':k===i?'current':'')+'" title="'+s[0]+'" aria-label="'+s[0]+'"></button>').join('')
 $('back').disabled=!i
 $('next').textContent=i===17?'Restart ↺':i===6?'Review draft →':'Next scene →'
 $('pause').disabled=false
 update()
 elapsed=0;setPause(false);schedule(t)
 if(reduced.matches)finish()
 else tick(performance.now())
 window.scrollTo(0,0)
}
function update(){
 main.querySelectorAll('input').forEach(x=>$(x.id+'Out').value=x.value)
 if($('advice')){
  const f=+$('freight').value,m=+$('message').value
  // Model the three most familiar options with the platform's default assumptions.
  const base=.08+.4*.67,good=6450*.35-50-f-129,bad=-50-f-100
  const options=[['Ship now',1,0,0],['WhatsApp',.97,.25,m],['Urdu call',.94,.42,15]]
   .map(([name,keep,reduction,cost])=>[name,keep*(1-base)*good+base*(1-reduction)*bad-cost])
   .sort((a,b)=>b[1]-a[1])
  $('advice').innerHTML=options.map(([name,val],i)=>row((i===0?'★ ':'')+name,money(val))).join('')+'<small>★ Highest of these three estimates</small>'
 }
 if($('savings')){
  const qty=+$('share').value*10,p=+$('price').value
  const diff=(1000-qty)*p,net=diff-350*+$('miss').value-1000*+$('lost').value
  $('savings').innerHTML=row('All buyers → '+qty+' buyers',money(p*1000)+' → '+money(qty*p))+sum(net>=0?'Potential gain':'Potential loss',money(Math.abs(net)))
 }
}
function openPanel(title,body,cls=''){
 if(!modal.open){playingBefore=!paused&&!$('pause').disabled;if(playingBefore)setPause(true)}
 modal.className=cls;$('mt').textContent=title;$('contents').innerHTML=body
 if(!modal.open)modal.showModal()
 $('contents').scrollTop=0
}
function closePanel(){
 if(!modal.open)return
 modal.close();$('contents').replaceChildren()
 if(playingBefore)setPause(false)
}
function library(key){
 const [title,intro,items,photo]=topics[key]
 openPanel('Explore deeper · '+key,'<div class="library"><aside>'+Object.keys(topics).map(k=>button('dive',k,k,k===key?'selected':'')).join('')+'</aside><article><h2>'+title+'</h2><p>'+intro+'</p>'+items.map(([head,detail],i)=>'<details '+(i?'':'open')+'><summary>'+head+'</summary><p>'+detail+'</p></details>').join('')+(photo?'<img src="'+images[photo].src+'" alt="'+key+' portal capture">':'')+'</article></div>')
}
function showCase(stage){
 const labels=['Report missing cap','Send seller response','Reopen case','Start over']
 openPanel('Buyer Desk · private order link','<h2>Order #1042</h2><p>Amina · Lahore &nbsp; / &nbsp; Indus Supply</p>'+row('Parcel','Delivered')+row('Link lifetime','48 hours')+(stage>0?row('Buyer · The cap is missing.','Open'):'')+(stage>1?row('Seller · We can send the cap separately.','Answered'):'')+(stage>2?row('Buyer · I still need a tracking number.','Reopened'):'')+'<p>'+button('case',labels[stage],(stage+1)%4,'primary')+'</p><small>Fictional private case. No messages leave this device.</small>')
}
function act(a,v){
 switch(a){
 case 'go':closePanel();render(+v);break
 case 'next':
  if(index===6){
   if(branch){render(6);break}
   if($('approve').disabled)finish()
   openPanel('Merchant approval · simulated','<h2>Send this reply?</h2><p>'+reply+'</p><p>Only the WhatsApp message is approved. The order total stays at PKR 6,450.</p>'+button('approve','Approve and send','','primary')+' '+button('reject','Reject'));break
  }
  if(index===17)vote=''
  render((index+1)%scenes.length);break
 case 'back':if(index)render(index-1);break
 case 'approve':closePanel();render(7);break
 case 'reject':closePanel();render(6,'rejected');break
 case 'restore':render(6);break
 case 'vote':vote=v;render(3);break
 case 'pause':if(!$('pause').disabled)setPause(!paused);break
 case 'replay':render(index,branch);break
 case 'skip':if(paused)setPause(false);finish();break
 case 'full':(document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen()).catch(()=>openPanel('Full screen','Use F11 in the browser.'));break
 case 'close':closePanel();break
 case 'notes':openPanel('Presenter notes · '+clock(scenes[index][1]),'<h2>'+scenes[index][2]+'</h2><p>'+scenes[index][8]+'</p><small>Next · '+(scenes[index+1]?.[0]||'Questions')+'</small>');break
 case 'menu':openPanel('Presentation · 15 minutes','<div class="index">'+scenes.map(([name,s],i)=>button('go',pad(i+1)+' &nbsp; '+name+' · '+clock(s),i,i===index?'primary':'')).join('')+button('library','All deep dives ↗')+'</div>');break
 case 'help':openPanel('Keyboard controls',row('Next / previous scene','→ / ←')+row('Pause or resume','Space')+row('Replay / reveal all','R / S')+row('Full screen','F')+row('Scene list / presenter notes','M / N')+row('Explore deeper / demo app','D / A')+row('Return to your scene','Esc')+'<p>Scenes wait for you. The time shown is the speaking budget from the start of this scene. Use synthetic data only. The walkthrough is silent.</p>');break
 case 'ahmed':openPanel('Alternative order · Ahmed in Karachi','<h2>What should the team do?</h2>'+row('Previous failed COD order','+35')+row('Three orders on the same phone in 24 hours','+20')+sum('Check with the buyer','55 / 100')+'<p>Choose Ahmed’s reply to see the decision.</p>'+['Mujhe yeh order nahi chahiye','Send it without the cap.','Yes, send it.'].map((x,k)=>button('ahmedReply',x,k)).join(' ')+'<p aria-live="polite" id="ahmedResult"></p>');break
 case 'ahmedReply':$('ahmedResult').textContent=['Hold / cancel · Ahmed does not want the order. Staff must check Shopify separately.','Staff review · A change to the basket needs clarification.','Buyer confirmed · Check the address and any store conflicts before packing.'][+v];break
 case 'zoom':openPanel('Portal capture · synthetic workspace','<img alt="Merchant portal capture" src="'+images[v].src+'">');break
 case 'library':library('Market');break
 case 'dive':library(v||scenes[index][7]);break
 case 'app':openPanel('Demo app · separate sample workspace · resets on close','<iframe title="Merchant demo" sandbox="allow-scripts allow-forms"></iframe>','app');modal.querySelector('iframe').srcdoc=offlinePortal;break
 case 'store':openPanel('Connect a store · portal captures','<h2>From authorization to first sync</h2><p>Choose a setup step. All accounts and responses are fictional.</p>'+[['shopify','Prepare'],['authorize','Authorize'],['synced','First sync'],['woo','WooCommerce'],['erp','ERP'],['import','CSV']].map(([key,name])=>button('storeShot',name,key)).join(' ')+'<img id="setupShot" alt="Connection settings" src="'+images.shopify.src+'">');break
 case 'storeShot':$('setupShot').src=images[v].src;break
 case 'call':openPanel('Urdu call · simulated · separate call permission','<h2>Confirm by phone</h2><p lang="ur" dir="rtl" style="font-size:1.7em">آرڈر کی تصدیق کے لیے ایک دبائیں، منسوخ کرنے کے لیے دو دبائیں۔</p><p>Press 1 to confirm or 2 to decline.</p>'+button('digit','1 · Confirm','1')+' '+button('digit','2 · Decline','2')+'<div id="answer" aria-live="polite"></div>');break
 case 'digit':$('answer').innerHTML=sum('Key '+v,v==='1'?'Buyer confirmed':'Hold / cancel')+'<p>'+(v==='1'?'Staff check the address before packing.':'Dispatch is held. Shopify cancellation is separate.')+'</p>';break
 case 'outcomes':openPanel('Hassan · compare courier evidence','<h2>What happened at the door?</h2><p>Select a terminal outcome for the linked shipment.</p>'+['Delivered','Returned','Refused'].map((x,k)=>button('outcome',x,k)).join(' ')+'<p id="outcome"></p>');break
 case 'outcome':$('outcome').textContent=['Delivery recorded. Check the courier statement for settlement.','The parcel came back. This alone tells us nothing about buyer intent.','A reported refusal needs independent staff evidence before training.'][+v];break
 case 'case':showCase(+v||0);break
 case 'audit':openPanel('Historical audit · fictional 90-day export','<h2>What did failed trips cost?</h2>'+row('Settled shipments','100')+row('Delivered / returned / refused','86 / 10 / 4')+row('Failed freight · 14 × PKR 350','PKR 4,900')+sum('If 10% of that cost were prevented','PKR 490')+'<p>Pending orders are excluded. This is an opportunity estimate. A controlled trial is needed to measure savings.</p>');break
 }
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-do]');if(b)act(b.dataset.do,b.dataset.value)})
main.addEventListener('input',update)
modal.oncancel=e=>{e.preventDefault();closePanel()}
window.addEventListener('message',e=>{if(e.source===modal.querySelector('iframe')?.contentWindow&&e.data==='return-to-tour')closePanel()})
document.onfullscreenchange=()=>$('full').textContent=document.fullscreenElement?'Exit full screen':'Full screen'
document.addEventListener('keydown',e=>{
 if(e.ctrlKey||e.metaKey||e.altKey||e.repeat||modal.open||e.target.matches('input,textarea,select'))return
 const action={ArrowLeft:'back',ArrowRight:'next',' ':'pause',r:'replay',s:'skip',n:'notes',d:'dive',a:'app',f:'full',m:'menu','?':'help'}[e.key.length===1?e.key.toLowerCase():e.key]
 if(action){e.preventDefault();act(action)}
})
render(0)

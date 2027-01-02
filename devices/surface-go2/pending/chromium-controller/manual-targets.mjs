// Manual mode: manage only the known local home and freshly created target.
// Do not read DOM, close tabs, return target metadata, or adopt other tabs.
export function isFaceboardHome(value,start){
 try{
  const u=new URL(value),home=new URL(start);
  return u.protocol===home.protocol&&u.origin===home.origin&&u.pathname==='/'&&!u.search&&!u.hash&&!u.username&&!u.password;
 }catch{return false;}
}
export function chooseHome(pages,previous,start){
 const homes=pages.filter(t=>t.type==='page'&&isFaceboardHome(t.url,start));
 // Duplicates of the exact local home are harmless: keep the remembered
 // target while it exists, otherwise choose a deterministic existing home.
 return homes.find(t=>t.targetId===previous)?.targetId??homes.map(t=>t.targetId).sort()[0]??null;
}
export async function openManualTarget(url,{call,pages,diagnose=()=>{},sleep=ms=>new Promise(r=>setTimeout(r,ms))}){
 const {targetId}=await call('Target.createTarget',{url:'about:blank'});
 const {sessionId}=await call('Target.attachToTarget',{targetId,flatten:true});
 let navigation;
 try{navigation=await call('Page.navigate',{url},sessionId);}
 finally{await call('Target.detachFromTarget',{sessionId}).catch(()=>{});}
 if(navigation.errorText||!navigation.loaderId){diagnose('NAVIGATION_FAILED');throw Error('Browser navigation failed');}
 await call('Target.activateTarget',{targetId});
 for(let i=0;i<25;i++){
  const target=(await pages()).find(t=>t.targetId===targetId);
  if(target?.url===url){diagnose('TARGET_CONFIRMED');return targetId;}
  if(target&&target.url&&target.url!=='about:blank'){diagnose('TARGET_URL_CHANGED');return null;}
  await sleep(100);
 }
 diagnose('TARGET_UNCONFIRMED');return null;
}

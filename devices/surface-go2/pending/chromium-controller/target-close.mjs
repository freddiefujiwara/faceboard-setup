// The CDP target list is a snapshot. A page may disappear between the
// list and Target.closeTarget, or remain listed briefly after close.
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export async function closeTarget(id,{pages,call,wait=delay,pollLimit=80}){
  const exists=async()=> (await pages()).some(p=>p.targetId===id);
  if(!await exists())return;
  try{
    await call('Target.closeTarget',{targetId:id});
  }catch(error){
    // Only an independently confirmed disappearance is equivalent to close.
    // A failure on a still-existing target must propagate.
    if(!await exists())return;
    throw error;
  }
  for(let n=0;n<pollLimit;n++){
    if(!await exists())return;
    await wait(25);
  }
  throw Error('Target did not close');
}

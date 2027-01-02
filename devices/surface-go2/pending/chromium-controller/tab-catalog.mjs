import {isIP} from 'node:net';
import {resolvePublic} from './public-text.mjs';
export function publicTabOrigin(value,registered=[]){
 try{
  const u=new URL(value), host=u.hostname;
  if(u.protocol!=='https:'||u.username||u.password||u.port||u.search||u.hash||isIP(host)||!host.includes('.')||/\.(?:local|localhost|internal|test|invalid)$/u.test(host)||! /^[a-z0-9.-]{1,253}$/u.test(host))return null;
  if(registered.some(v=>{try{return new URL(v).origin===u.origin;}catch{return false;}}))return null;
  return u.origin;
 }catch{return null;}
}
export function tabCatalog({pages,activate,registered=()=>[],verify=resolvePublic,diagnose=()=>{}}){
 let next=1;
 const known=new Map();
 const label=(url)=>publicTabOrigin(url,registered());
 async function remember(id,url){
  const origin=label(url);
  if(!origin){diagnose('CATALOG_INELIGIBLE');return;}
  if(known.has(id)||known.size>=20||next>999999)return;
  let timer;try{await Promise.race([verify(new URL(origin).hostname),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('DNS timeout')),2000);})]);}
  catch{diagnose('CATALOG_DNS_UNVERIFIED');return;}finally{clearTimeout(timer);}
  if(known.has(id)||known.size>=20||next>999999)return;
  if(!(await pages()).some(t=>t.targetId===id&&t.url===url)||label(url)!==origin){diagnose('CATALOG_TARGET_CHANGED');return;}
  known.set(id,{number:next++,origin,url});diagnose('CATALOG_REGISTERED');
 }
 function forget(id){known.delete(id);}
 function changed(id,url){if(known.has(id)&&known.get(id).url!==url)forget(id);}
 async function current(){
  const visible=await pages(), byId=new Map(visible.map(t=>[t.targetId,t]));
  for(const [id,row] of known){if(byId.get(id)?.url!==row.url||label(row.url)!==row.origin)forget(id);}
  return [...known.entries()];
 }
 return {remember,forget,changed,clear:()=>known.clear(),async list(){return (await current()).map(([,r])=>({number:r.number,host:new URL(r.origin).hostname}));},
  async select(number){const match=(await current()).find(([,r])=>r.number===number);if(!match)throw Error('Tab unavailable');await activate(match[0]);return true;}};
}

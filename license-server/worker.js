// Illumoria Manager license server — Cloudflare Worker + KV.
// Bindings: LICENSES (KV), ADMIN_SECRET (secret), HMAC_SECRET (secret).
// Keys are stored only as SHA-256 hashes in KV.
// IP lock: a key may be pre-locked to an IP at generation (ip_lock);
// otherwise it locks to the first activation IP. Activation/verify
// from any other IP is rejected.
const enc = new TextEncoder();
async function sha256hex(s){const b=await crypto.subtle.digest("SHA-256",enc.encode(s));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,"0")).join("");}
async function hmac(secret,msg){const k=await crypto.subtle.importKey("raw",enc.encode(secret),{name:"HMAC",hash:"SHA-256"},false,["sign"]);const s=await crypto.subtle.sign("HMAC",k,enc.encode(msg));return [...new Uint8Array(s)].map(x=>x.toString(16).padStart(2,"0")).join("");}
function json(obj,status=200){return new Response(JSON.stringify(obj),{status,headers:{"Content-Type":"application/json"}});}
async function signed(env,obj){const body={...obj,ts:new Date().toISOString()};body.sig=await hmac(env.HMAC_SECRET,JSON.stringify(body));return json(body);}
function genKey(){const cs="ABCDEFGHJKMNPQRSTUVWXYZ23456789";const r=crypto.getRandomValues(new Uint8Array(16));let s="";for(let i=0;i<16;i++){if(i&&i%4===0)s+="-";s+=cs[r[i]%cs.length];}return "ILLU-"+s;}
function isAdmin(req,env){const a=req.headers.get("Authorization")||"";return env.ADMIN_SECRET&&a==="Bearer "+env.ADMIN_SECRET;}
async function loadKey(env,key){if(!key)return null;const h=await sha256hex(key.trim().toUpperCase());const v=await env.LICENSES.get("key:"+h);return v?{hash:h,rec:JSON.parse(v)}:null;}
async function saveKey(env,hash,rec){await env.LICENSES.put("key:"+hash,JSON.stringify(rec));}
function statusOf(rec){if(rec.revoked)return "revoked";if(Date.now()>Date.parse(rec.expires_at))return "expired";return "active";}
function validIp(s){
  if(!s)return false;
  if(/^\d{1,3}(\.\d{1,3}){3}$/.test(s))return s.split(".").every(p=>parseInt(p,10)<=255);
  return /^[0-9a-fA-F:]+$/.test(s)&&s.includes(":");
}
function publicInfo(rec){
  return {note:rec.note||"",status:statusOf(rec),days:rec.days||null,
    created_at:rec.created_at,expires_at:rec.expires_at,
    ip_lock:rec.ip_lock||null,ip:rec.ip||null,
    activated_at:rec.activated_at||null,last_verify:rec.last_verify||null};
}
export default{async fetch(req,env){
  const url=new URL(req.url);const path=url.pathname;
  if(path==="/"||path==="/health")return json({ok:true,service:"illumoria-license"});
  let body={};if(req.method==="POST"){try{body=await req.json();}catch(e){return json({ok:false,error:"bad_json"},400);}}
  if(path==="/admin/keys"&&req.method==="POST"){
    if(!isAdmin(req,env))return json({ok:false,error:"unauthorized"},401);
    const days=Math.max(1,Math.min(36500,parseInt(body.days||30,10)||30));
    let ipLock=String(body.ip_lock||"").trim()||null;
    if(ipLock&&!validIp(ipLock))return json({ok:false,error:"invalid_ip"},400);
    const key=genKey();const hash=await sha256hex(key);
    const now=new Date();const exp=new Date(now.getTime()+days*864e5);
    const rec={note:String(body.note||""),days,created_at:now.toISOString(),expires_at:exp.toISOString(),ip_lock:ipLock,ip:null,activated_at:null,revoked:false,last_verify:null};
    await saveKey(env,hash,rec);
    return json({ok:true,key,expires_at:rec.expires_at,days,note:rec.note,ip_lock:ipLock});
  }
  if(path==="/admin/keys"&&req.method==="GET"){
    if(!isAdmin(req,env))return json({ok:false,error:"unauthorized"},401);
    const list=await env.LICENSES.list({prefix:"key:"});const out=[];
    for(const k of list.keys){const v=await env.LICENSES.get(k.name);if(v){const r=JSON.parse(v);out.push({hash:k.name.slice(4,16),...publicInfo(r)});}}
    out.sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)));
    return json({ok:true,keys:out});
  }
  if(path==="/admin/check"&&req.method==="POST"){
    if(!isAdmin(req,env))return json({ok:false,error:"unauthorized"},401);
    const f=await loadKey(env,body.key);if(!f)return json({ok:false,error:"invalid_key"},404);
    return json({ok:true,key_info:{hash:f.hash.slice(0,12),...publicInfo(f.rec)}});
  }
  if(path==="/admin/revoke"&&req.method==="POST"){
    if(!isAdmin(req,env))return json({ok:false,error:"unauthorized"},401);
    const f=await loadKey(env,body.key);if(!f)return json({ok:false,error:"invalid_key"},404);
    f.rec.revoked=true;await saveKey(env,f.hash,f.rec);
    return json({ok:true,status:"revoked"});
  }
  if((path==="/activate"||path==="/verify")&&req.method==="POST"){
    // Server-side IP only: CF-Connecting-IP is set by Cloudflare and
    // cannot be spoofed by the client. Body ip is ignored when the
    // header exists (kept only as local-dev fallback without CF).
    const cfIp=req.headers.get("CF-Connecting-IP");
    const ip=String(cfIp||body.ip||"").trim();
    const f=await loadKey(env,body.key);
    if(!f)return signed(env,{ok:false,error:"invalid_key"});
    const rec=f.rec;const st=statusOf(rec);
    if(st!=="active")return signed(env,{ok:false,error:st,status:st,expires_at:rec.expires_at});
    const lockedTo=rec.ip_lock||rec.ip||null;
    if(lockedTo&&lockedTo!==ip)return signed(env,{ok:false,error:"ip_mismatch",status:"active",expires_at:rec.expires_at,ip_lock:lockedTo});
    if(path==="/activate"&&!rec.ip){rec.ip=ip||rec.ip_lock||null;rec.activated_at=new Date().toISOString();}
    rec.last_verify=new Date().toISOString();await saveKey(env,f.hash,rec);
    return signed(env,{ok:true,status:"active",expires_at:rec.expires_at,ip:rec.ip,ip_lock:rec.ip_lock||null,note:rec.note});
  }
  return json({ok:false,error:"not_found"},404);
}};

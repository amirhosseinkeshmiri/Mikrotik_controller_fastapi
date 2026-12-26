import { useState } from "react";
import { tr as t, num, type Inspection } from "@/lib/locale";

export type Stats = {bound:boolean; frozen:boolean; error?:number; sent?:string[]; received?:number; valid?:number; errors?:[string,number][]};

export function NetworkPanel({info, choose, inspect=false, stats, result, refresh}:{
  info:Inspection; choose:(ip:string)=>void; inspect?:boolean; stats?:Stats; result:string; refresh:()=>void;
}) {
  const [range,setRange]=useState("");
  const [hits,setHits]=useState<string[]>([]);
  const [checking,setChecking]=useState(false);
  const [notice,setNotice]=useState("");
  const report = [
    "MNDP UDP 5678", new Date().toISOString(), stats?.frozen?"PyInstaller":"source / unknown",
    ...info.rows.map((r,i)=>[i+1,r.cidr,r.netmask,r.gateway,r.broadcast,r.profile].join(" | ")),
    JSON.stringify(stats), "Private rule: "+String(info.rule), "REST: "+result
  ].join("\n");
  async function perform(action:"copy"|"export"|"firewall"|"local"){
    try {
      setNotice("");
      if(action==="local"){
        setChecking(true); setHits([]);
        const ips=await window.desktopNetwork?.run("local",range);
        if(ips) {setHits(ips); setNotice(ips.length?"Unverified HTTPS candidates":"No verified result");}
      } else {
        const done=await window.desktopNetwork?.run(action,report);
        if(done!==false) setNotice("Done");
        if(action==="firewall") refresh();
      }
    } catch {setNotice("Check Windows permissions and try again.");}
    finally { if(action==="local") setChecking(false); }
  }
  return <section className="network">
    {!info.rows.length && <p>{t("No external IPv4 adapter detected. Check the cable or Wi-Fi.")}</p>}
    {info.unavailable && <p>{t("Check Windows permissions and try again.")}</p>}
    {info.rows.map(row=><div key={row.cidr+row.name} className="adapter">
      <strong><bdi>{row.name}</bdi> · {t(row.profile || "Unknown")}</strong>
      <bdi dir="ltr">{row.cidr} · {row.netmask}</bdi>
      <span>{t("Broadcast")} <bdi>{row.broadcast || "—"}</bdi></span>
      {row.gateway && <button onClick={()=>choose(row.gateway!)}>{t("Try gateway")} <bdi>{row.gateway}</bdi></button>}
    </div>)}
    {inspect && <>
      <h2>MNDP · UDP 5678</h2>
      <p>{t("Listener during last search")} · {t(stats?.bound?"Bound":stats?.error?"Failed":"Unknown")} · {stats?.frozen?"PyInstaller":"—"}</p>
      <p>{t("Sent to")} <bdi>{stats?.sent?.join(", ") || "—"}</bdi></p>
      <p>{t("Packets / valid")} · {num(stats?.received??0)} / {num(stats?.valid??0)}</p>
      {stats?.error && <p role="alert">{t([98,10048,48].includes(stats.error)?"Close other listeners on UDP 5678 and retry.":"Check permissions and UDP 5678.")} <bdi>{stats.error}</bdi></p>}
      {!!stats?.errors?.length && <p>{t("Check the adapter route and broadcast permissions.")} <bdi>{JSON.stringify(stats.errors)}</bdi></p>}
      <p>{t("Private firewall rule")} · {t(info.rule===undefined?"Unknown":info.rule?"Enabled":"Not detected")}</p>
      <p>{t("LocalSubnet only. Administrator consent required. This does not diagnose a firewall block.")}</p>
      {info.rule===false && <button onClick={()=>void perform("firewall")}>{t("Allow local discovery")}</button>}
      <h2>{t("Optional local HTTPS check")}</h2>
      <p>{t("Only on your authorized LAN. Up to 32 nearby private addresses, TCP 443, 5 seconds. No login.")}</p>
      <select aria-label={t("Adapter")} value={range} disabled={checking} onChange={e=>{setRange(e.target.value);setHits([]);}}>
        <option value="">{t("Select adapter")}</option>
        {info.rows.map(r=><option key={r.cidr} value={r.cidr}>{r.name} · {r.cidr}</option>)}
      </select>
      <button disabled={!range || checking} onClick={()=>void perform("local")}>{t("Check subnet")}</button>
      {checking && <button onClick={()=>void window.desktopNetwork?.run("cancel")}>{t("Stop")}</button>}
      {hits.map(ip=><button key={ip} onClick={()=>choose(ip)}>{ip}</button>)}
      <hr/>
      <button onClick={()=>void perform("copy")}>{t("Copy diagnostics")}</button>
      <button onClick={()=>void perform("export")}>{t("Save report")}</button>
      <p>{t("Reports contain local network addresses. Review before sharing.")}</p>
      <p role="status">{t(notice)}</p>
    </>}
  </section>;
}

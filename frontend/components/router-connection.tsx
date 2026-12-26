"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { useTranslation } from "react-i18next";
import { UsersPage } from "./users-page";
import i18n, { applyPreferences, defaults, date, num, tr as t, type Preferences, type Inspection } from "@/lib/locale";
import help from "@/lib/help.json";
import { NetworkPanel, type Stats } from "./network-panel";
import { formatBytes } from "@/lib/format";
import { AuthGate } from "@/components/auth-gate";
import { DatabaseSettings } from "@/components/database-settings";

type Neighbor = { address: string; mac: string; identity?: string; version?: string; board?: string; platform?: string };
type Profile = { host: string; port: number; username: string; password: string; ca: string };
type Saved = Pick<Profile, "host" | "port" | "username">;
type Snapshot = Record<string, Record<string, unknown> | Record<string, unknown>[]>;
declare global {
  interface Window {
    desktopRouters?: {
      list(): Promise<Saved[]>;
      load(index: number): Promise<Profile | null>;
      save(profile: Profile): Promise<void>;
    };
  }
}

const pages=["Dashboard","Router Connection","Users","Online devices","Usage report","Database & Backup","Settings","Connection diagnostics","Help","About"];
const steps=Object.entries(help).slice(0,9);
const remedies:Record<string,string>={
  tls:"Check the router certificate name and import its trusted CA (PEM).",
  credentials:"Check the RouterOS username and password.",
  permissions:"Use a RouterOS account with REST and read permissions.",
  "rest-unavailable":"Check the HTTPS port and enable RouterOS www-ssl and REST.",
  unsupported:"RouterOS 7 is required.",
  "invalid-response":"The endpoint did not return valid RouterOS data.",
  unreachable:"Check the address, HTTPS port, www-ssl, firewall and network route.",
};

function Results({snapshot, page}:{snapshot:Snapshot; page:number}) {
  const keys=page===0?["identity","resource","servers"]:page===2?["users","profiles"]:page===3?["sessions"]:page===4?["users","sessions"]:Object.keys(snapshot);
  return <article aria-label={t("Router information")}>
    <p>{t("Read-only snapshot. Reconnect for current values.")}</p>
    {page===4 && <p>{t("Account counters and sessions overlap. Do not add them. No real history yet.")}</p>}
    {keys.map(key=>{
      const data=snapshot[key];
      const rows=Array.isArray(data)?data:data?[data]:[];
      const columns=Array.from(new Set(rows.flatMap(r=>Object.keys(r)))).filter(c=>page!==4 || ["user","name","bytes-in","bytes-out","limit-bytes-total"].includes(c));
      return <section key={key}><h2>{t(key)} · {num(rows.length)}</h2>
      {!rows.length?<p>{t("No records returned.")}</p>:<div className="table-scroll"><table className="data-table"><thead><tr>{columns.map(c=><th key={c}>{t(c)}</th>)}</tr></thead>
      <tbody>{rows.map((row,index)=><tr key={index}>{columns.map(c=><td key={c}><bdi dir="ltr">{c==="limit-bytes-total" && !Number(row[c])?t("Unlimited"):(c.includes("bytes")||c.includes("memory"))&&row[c]!=null?formatBytes(Number(row[c])):typeof row[c]==="boolean"?t(row[c]?"Yes":"No"):String(row[c]??"—")}</bdi></td>)}</tr>)}</tbody></table></div>}
      </section>;
    })}
  </article>;
}

export function RouterConnection({ children }: { children: ReactNode }) {
  const [form, setForm] = useState<Profile>({ host: "", port: 443, username: "", password: "", ca: "" });
  const [remember, setRemember] = useState(false);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [routers, setRouters] = useState<Neighbor[]>([]);
  const [warning, setWarning] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  useTranslation(undefined,{i18n});
  const [prefs,setPrefs]=useState(defaults);
  const [page,setPage]=useState(1);
  const [step,setStep]=useState(defaults.language==="fa"?0:-1);
  const [info,setInfo]=useState<Inspection>({rows:[]});
  const [stats,setStats]=useState<Stats>();
  const [seen,setSeen]=useState<Record<string,number>>({});
  const [last,setLast]=useState(0);
  const [result,setResult]=useState("");
  const [auto,setAuto]=useState(true);
  const [demo,setDemo]=useState(false);
  const discovery = useRef<AbortController | null>(null);
  const [lastRead,setLastRead]=useState(0);
  const wizard=step>=0;
  const searchPage=page===7 || (page===1 && (!wizard || step===2));
  function preferences(next:Preferences) {
    applyPreferences(next);
    setPrefs(next);
    void window.desktopNetwork?.run("save",next).catch(()=>setMessage("Could not save preferences."));
  }
  useEffect(()=>{
    void window.desktopNetwork?.run("preferences").then(value=>{
      setPrefs(value); applyPreferences(value);
      setStep(value.setup?-1:0);
    }).catch(()=>setMessage("Could not load preferences."));
  },[]);

  async function refresh() {
    if (discovery.current) return;
    const controller = new AbortController();
    discovery.current = controller;
    setFinding(true);
    setWarning("");
    const timeout=setTimeout(()=>{controller.abort();setWarning("Search timed out. Check the network adapter.");},13000);
    try {
      const current=await window.desktopNetwork?.run("inspect");
      if(controller.signal.aborted) return;
      if(current) setInfo(current);
      const response = await fetch("/api/desktop/neighbors", { signal: controller.signal,
        method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({interfaces:current?.rows.map(r=>r.cidr)??[]}) });
      if (!response.ok) throw new Error();
      const body = await response.json();
      if(controller.signal.aborted) return;
      const now=Date.now();
      setLast(now);
      setStats(body.stats);
      setRouters(previous=>{
        const combined=new Map(previous.map(r=>[r.mac,r]));
        for(const row of body.routers) combined.set(row.mac,row);
        return [...combined.values()].slice(-256);
      });
      setSeen(previous=>({...previous,...Object.fromEntries(body.routers.map((r:Neighbor)=>[r.mac,now]))}));
      setWarning(body.warning?"UDP 5678 unavailable. Enter an address manually.":body.routers.length?"":"No MikroTik detected. Try a manual address or diagnostics.");
    } catch {
      if (!controller.signal.aborted) setWarning("Discovery unavailable. Enter an address manually.");
    } finally {
      clearTimeout(timeout);
      if (discovery.current === controller) {
        discovery.current = null;
        setFinding(false);
      }
    }
  }

  useEffect(() => {
    const start = setTimeout(() => {
      if(!discovery.current) setFinding(false);
      if(searchPage && auto) void refresh();
      if(step===1) void window.desktopNetwork?.run("inspect").then(setInfo).catch(()=>setWarning("Check the network adapter."));
      void window.desktopRouters?.list().then(setSaved).catch(()=>setMessage("Secure storage unavailable."));
    }, 0);
    const timer = setInterval(() => { if(searchPage && auto) void refresh(); }, 15000);
    return () => {
      clearTimeout(start);
      clearInterval(timer);
      discovery.current?.abort();
      discovery.current = null;
    };
  }, [auto,searchPage,step]);

  function changePage(index:number){
    if(index===1 && demo) setSnapshot(null);
    setPage(index);
    if(index!==1) setForm(current=>({...current,password:""}));
    if(index===1) setDemo(false);
    if(index!==1) setStep(-1);
  }
  const set = <K extends keyof Profile>(key: K, value: Profile[K]) => {
    setForm(current => ({ ...current, [key]: value }));
    setSnapshot(null);
    setMessage("");
    setResult("");
  };
  function choose(address:string){
    setForm(current=>({...current,host:address,password:"",ca:""}));
    setRemember(false);setSnapshot(null);setResult("");setMessage("");
    changePage(1);
    if(wizard) setStep(3);
  }

  async function connect(save:boolean) {
    if(wizard && step!==6) return;
    setSnapshot(null);
    setBusy(true);
    setMessage("Connecting over HTTPS…");
    setResult("");
    try {
      const profile = { ...form, host: form.host.trim() };
      const response = await fetch("/api/desktop/connect", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile),
      });
      const body = await response.json();
      if (!response.ok) {
        const code=Object.hasOwn(remedies, body.code)?body.code:"fields";
        setResult(code);
        setMessage(remedies[code] || (typeof body.detail==="string" && !window.desktopNetwork?body.detail:"Check the address, port and username."));
        return;
      }
      setLastRead(Date.now());
      setSnapshot(body);
      setResult("ok");
      setMessage(body.servers.length ? "Connected. Router data is read-only." : "Connected. No HotSpot servers were found.");
      if(wizard) setStep(7);
      else if(save) setPage(0);
      if (save && remember) {
        try {
          if (!window.desktopRouters) throw new Error();
          await window.desktopRouters.save(profile);
          setSaved(await window.desktopRouters.list());
        } catch {setMessage("Connected, but secure storage is unavailable.");}
      }
    } catch {
      setResult("local");setMessage("Connection failed. Restart the application.");
    } finally {
      setBusy(false);
      setForm(current=>({...current,password:""}));
    }
  }

  const reload=<div className="tools">
    <button disabled={finding} onClick={()=>void refresh()}>{t("Refresh")}</button>
    {finding && <button onClick={()=>{discovery.current?.abort();setAuto(false);setWarning("Search stopped.");}}>{t("Stop")}</button>}
    <label><input type="checkbox" checked={auto} onChange={e=>setAuto(e.target.checked)}/> {t("Every 15 seconds")}</label>
    {finding && <span>{t("Listening for 6 seconds…")}</span>}
    {last>0 && <small>{t("Last search")} · {date(last)}</small>}
  </div>;
  const neighbors=<section>
    <h2>{t("Discovered Routers")}</h2>
    <p>{t("Unverified neighbors. Confirm the address before entering credentials.")}</p>
    {reload}
    {warning && <p role="status">{t(warning)}</p>}
    {routers.map(device=><button className="device" key={device.mac} disabled={busy} onClick={()=>choose(device.address)}>
      <bdi dir="ltr">{[device.identity,device.address,device.mac,device.version,device.board,device.platform].filter(Boolean).join(" · ")}</bdi>
      <small>{t(seen[device.mac]===last?"Last seen":"Previous result")} · {date(seen[device.mac])}</small>
    </button>)}
  </section>;
  const profiles=<section><h2>{t("Saved Routers")}</h2>
    {!saved.length && <p>{t("No saved profiles.")}</p>}
    {saved.map((profile,index)=><button key={index} disabled={busy} onClick={()=>void window.desktopRouters?.load(index).then(value=>{
      if(value){setForm(value);setSnapshot(null);setRemember(true);setResult("");if(wizard)setStep(4);}
    }).catch(()=>setMessage("Could not unlock saved credentials."))}><bdi>{profile.username}@{profile.host}:{profile.port}</bdi></button>)}
  </section>;
  const fields=<form onSubmit={event=>{event.preventDefault();void connect(true);}}>
    <fieldset disabled={busy}>
      {(!wizard || step===3) && <>
        <label>{t("Connect To")} <input dir="ltr" required placeholder="IP / DNS" value={form.host} onChange={e=>{set("host",e.target.value);set("password","");setRemember(false);}}/></label>
        <label title={t("Use the configured www-ssl port.")}>{t("HTTPS Port")} ⓘ <input dir="ltr" type="number" min={1} max={65535} value={form.port} onChange={e=>{set("port",Number(e.target.value));set("password","");setRemember(false);}}/></label>
      </>}
      {(!wizard || step===4) && <>
        <label>{t("Username")} <input dir="ltr" required value={form.username} onChange={e=>set("username",e.target.value)}/></label>
        <label>{t("Password")} <input dir="ltr" type="password" autoComplete="off" value={form.password} onChange={e=>set("password",e.target.value)}/></label>
        <label><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/> {t("Remember Credentials")}</label>
      </>}
      {(!wizard || step===5) && <details open={step===5}><summary title={t("Use only a CA from a trusted source.")}>{t("Advanced TLS Settings")} ⓘ</summary>
        <p>{t("Import a trusted router CA in PEM format. Hostname verification remains enabled.")}</p>
        <input aria-label={t("Router CA certificate")} type="file" accept=".pem,.crt" onChange={e=>{
          const file=e.target.files?.[0];
          if (!file) return;
          if(file.size>65536){setMessage("CA file exceeds 64 KiB.");return;}
          void file.text().then(pem=>set("ca",pem)).catch(()=>setMessage("Could not read the CA file."));
        }}/>
        {form.ca && <button type="button" onClick={()=>set("ca","")}>{t("Remove imported CA")}</button>}
      </details>}
      {(!wizard || step===6) && <div className="tools">
        <button type="button" disabled={!form.host || !form.username} onClick={()=>void connect(false)}>{t("Test Connection")}</button>
        <button className="primary" type="submit">{t("Connect")}</button>
      </div>}
      {wizard && step!==6 && <button type="submit" hidden disabled/>}
    </fieldset>
  </form>;
  const connected=snapshot&&!demo;
  const viewing=page===0||page===2||page===3||page===4;
  return <div className="workspace">
    <aside><div className="product"><strong>MikroTik</strong><span>HotSpot Manager</span></div>
      <p className="mode" data-online={!!connected}>{t(demo?"Demo · isolated":connected?"Read-only · last connection verified":"Disconnected")}</p>
      <nav>{pages.map((label,index)=><button disabled={busy} key={label} aria-current={page===index?"page":undefined} onClick={()=>changePage(index)}>{t(label)}</button>)}</nav>
      <button disabled={busy} onClick={()=>{setDemo(!demo);setSnapshot(null);setRemember(false);setForm({...form,password:""});setMessage("");setResult("");setStep(-1);setPage(demo?1:0);}}>{t(demo?"Leave Demo Mode":"Explicit Demo Mode")}</button>
    </aside>
    <main className="desk">
      <header><span>{t("Workspace")} / {t(pages[page])}</span><bdi>{connected?form.host:"MikroTik HotSpot Manager"}</bdi></header>
      {page===1 && <section className="paper">
        <h1>{t("Router Connection")}</h1>
        {wizard && step===0 && <button onClick={()=>preferences({...prefs,language:prefs.language==="fa"?"en":"fa"})}>{prefs.language==="fa"?"English":"فارسی"}</button>}
        {wizard?<div className="guide">
          <progress max={9} value={step+1}/><small>{num(step+1)} / {num(9)}</small>
          <h2>{t(steps[step][0])}</h2><p>{t(steps[step][1])}</p>
          {step===1 && <NetworkPanel info={info} choose={choose} result={result} refresh={refresh}/>}
          {step===2 && <>{neighbors}<button onClick={()=>setStep(3)}>{t("Enter address manually")}</button></>}
          {step===3 && profiles}
          {step>=3 && step<=6 && fields}
          {step===6 && <bdi>{form.username}@{form.host}:{form.port}</bdi>}
          {step===7 && snapshot && <Results snapshot={snapshot} page={0}/>}
          <div className="tools">
            {step>0 && <button disabled={busy} onClick={()=>setStep(step===7?4:step-1)}>{t("Back")}</button>}
            {step!==6 && <button className="primary" disabled={busy || (step===3&&!form.host.trim()) || (step===4&&!form.username) || (step>=7&&!snapshot)} onClick={()=>{
              if(step===8){preferences({...prefs,setup:true});setStep(-1);setPage(0);}
              else setStep(step+1);
            }}>{t(step===8?"Open dashboard":"Next")}</button>}
            <button disabled={busy} onClick={()=>{preferences({...prefs,setup:true});setStep(-1);}}>{t("Skip setup")}</button>
          </div>
        </div>:<>
          <div className="split"><div>{neighbors}{profiles}</div><div>{fields}</div></div>
          {snapshot && <Results snapshot={snapshot} page={1}/>}
        </>}
        {warning && !searchPage && <p>{t(warning)}</p>}
        {message && <p className="feedback" role="status">{t(message)}</p>}
        {result && result!=="ok" && <button onClick={()=>changePage(7)}>{t("Connection diagnostics")}</button>}
      </section>}
      {viewing && (demo && [0,2].includes(page)?<div key={prefs.language+prefs.calendar} className="demo" onClickCapture={e=>{if((e.target as Element).closest('a[href="/users"]')){e.preventDefault();setPage(2);}}}>
        <p>{t("Simulated data only")}</p>
        <AuthGate>{page===2?<UsersPage/>:children}</AuthGate></div>:<section className="paper">
          <h1>{t(pages[page])}</h1>
          {connected?<><p>{date(lastRead)}</p><Results snapshot={snapshot} page={page}/></>:<><p>{t(demo?"Unavailable in demo":"Connect to view read-only data.")}</p>
            <button onClick={()=>changePage(1)}>{t("Connect first")}</button></>}
          {message && <p>{t(message)}</p>}
        </section>)}
      {page===5 && <DatabaseSettings close={()=>changePage(1)}/>}
      {page===6 && <section className="paper"><h1>{t("Settings")}</h1>
        <label>{t("Language")} <select value={prefs.language} onChange={e=>preferences({...prefs,language:e.target.value==="en"?"en":"fa"})}><option value="fa">فارسی</option><option value="en">English</option></select></label>
        <label>{t("Calendar")} <select value={prefs.calendar} onChange={e=>preferences({...prefs,calendar:e.target.value==="gregory"?"gregory":"persian"})}><option value="persian">{t("Solar Hijri")}</option><option value="gregory">{t("Gregorian")}</option></select></label>
        <button onClick={()=>{setStep(0);changePage(1);}}>{t("Run setup again")}</button>
        <button onClick={()=>changePage(5)}>{t("Database & Backup")}</button>
      </section>}
      {page===7 && <section className="paper"><h1>{t(pages[page])}</h1>
        {reload}
        {warning && <p role="status">{t(warning)}</p>}
        <p>REST · <bdi>{t(result||"Unknown")}</bdi></p>
        <p>{t("TCP reachability")} · {t(["ok","credentials","permissions","rest-unavailable","unsupported","invalid-response"].includes(result)?"Verified":"Unknown")} / TLS · {t(result==="tls"?"Failed":["ok","credentials","permissions","rest-unavailable","unsupported","invalid-response"].includes(result)?"Verified":"Unknown")}</p>
        <p>{t(message||"Test Connection")}</p>
        <NetworkPanel info={info} choose={choose} inspect stats={stats} result={result} refresh={refresh}/>
        <button onClick={()=>changePage(1)}>{t("Router Connection")}</button>
      </section>}
      {page===8 && <section className="paper"><h1>{t("Help")}</h1>
        {Object.entries(help).map(([key,body])=><details key={key}><summary>{t(key)}</summary><p>{t(body)}</p></details>)}
      </section>}
      {page===9 && <section className="paper"><h1>MikroTik HotSpot Manager</h1><bdi>0.3.0-alpha.1 · Windows x64</bdi><p>{t("Read-only snapshot. Reconnect for current values.")}</p><p>{t("Vazirmatn · SIL Open Font License 1.1")}</p></section>}
    </main>
  </div>;
}

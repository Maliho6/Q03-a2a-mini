"use strict";
const $ = id => document.getElementById(id);
const put = (id, text) => { $(id).textContent = text; };
const fmt = x => x.toLocaleString("en-US");
const money = x => "¥" + fmt(x);
const historyRows = [];
let latest;
let pending = false;
function el(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function download(id, data, name) {
  const a = $(id);
  if (a.href) URL.revokeObjectURL(a.href);
  const blob = new Blob([JSON.stringify(data, null, 2)], {type:"application/json"});
  a.href = URL.createObjectURL(blob);
  a.download = name + ".json";
  a.hidden = false;
}
function showRaw(report) {
  put("json", JSON.stringify(report, null, 2));
  $("raw").showModal();
  $("json").scrollTop = 0;
}
function remember(report, code=200) {
  if (historyRows.some(d => d.trace_id === report.trace_id)) return;
  historyRows.unshift(report);
  const row = el("div", "", "record");
  const open = el("button", "查看 JSON");
  open.onclick = () => showRaw(report);
  if (code === 200) {
    const t = report.task.input, r = report.result;
    row.append(el("small", report.time.slice(11,19)),
      el("span", fmt(t.people)+" 人 / "+money(t.budget)),
      el("span", "成本 "+money(r.cost)),
      el("strong", r.over_budget ? "超支 "+money(r.over_by) : "可执行", r.over_budget?"negative":""));
  } else {
    row.append(el("small", "HTTP "+code),el("span","18 人 / ¥1,100"),
      el("span","无报价"),el("strong","交接失败","negative"));
  }
  row.append(el("small",report.trace_id.slice(0,8)),open);
  $("history").prepend(row);
  if (historyRows.length > 12) {
    historyRows.pop();
    $("history").lastElementChild.remove();
  }
  $("runs").hidden = false;
  put("count","最近 "+historyRows.length+" 次　·　按请求编号区分");
}
function render(d) {
  latest = d;
  const r = d.result, t = d.task.input, over = r.over_budget;
  const delta = Math.abs(r.cost - t.budget);
  put("state",over ? "超出预算" : "可执行");
  document.querySelector(".decision").classList.toggle("bad",over);
  const metrics = document.querySelector(".metrics");
  const digits = String(Math.max(r.cost,t.budget)).length;
  metrics.classList.toggle("compact",digits >= 6);
  metrics.classList.toggle("large",digits >= 8 || (digits >= 6 && innerWidth < 650));
  put("cost",money(r.cost)); put("cap",money(t.budget));
  put("gapLabel",over ? "超支金额" : "可用结余"); put("gap",money(delta));
  const total = Math.max(r.cost,t.budget);
  function segment(id, amount) {
    $(id).hidden = amount === 0;
    $(id).style.width = 100 * amount / total + "%";
  }
  const base = Math.min(r.fixed,t.budget);
  const variable = Math.min(t.budget,r.cost)-base;
  segment("base",base); segment("extra",variable);
  segment("excess",r.over_by); segment("unused",Math.max(0,t.budget-r.cost));
  put("fixed","预算内固定费 "+money(base));
  put("variable","预算内人员费 "+money(variable));
  put("diff",(over?"超支 ":"结余 ")+money(delta));
  $("diff").hidden = delta===0;
  $("variable").hidden = variable===0;
  $("fixed").hidden = base===0;
  put("advice",d.conclusion);
  $("options").replaceChildren();
  for (const option of d.alternatives) {
    const label = option.people !== t.people ? "改为 "+fmt(option.people)+" 人" : "增至 "+money(option.budget);
    const btn = el("button",label+" 重算 →");
    btn.onclick = () => setAndRun(option.people, option.budget);
    $("options").append(btn);
  }
  put("formula","Analyst　"+r.fixed+" 元 + "+r.unit+" 元/人 × "+fmt(t.people)+" 人 = "+fmt(r.cost)+" 元");
  for (const [id,agent] of [["p",d.planner],["a",r.analyst]])
    put(id,"PID "+agent.pid+" · :"+agent.port);
  put("ms",d.duration_ms+" ms");
  $("card").href="http://127.0.0.1:"+r.analyst.port+d.discovery.path;
  put("get","GET "+d.discovery.path);
  put("post","POST "+d.task.path+"  "+JSON.stringify(t));
  for (const [id,obj] of [["getStatus",d.discovery],["postStatus",d.task]]) {
    put(id,obj.status+" OK");
    $(id).append(el("span",obj.ms+" ms"));
  }
  put("answer","cost: "+r.cost+"   over_budget: "+over);
  put("check",r.trace_id===d.trace_id?"ID 匹配":"ID 异常");
  put("trace","Trace ID  "+d.trace_id);
  $("showJson").onclick=()=>showRaw(d);
  download("download",d,"result-"+d.trace_id);
  $("report").hidden=false;
  const n=document.querySelector(".network");
  n.classList.remove("pulse");
  void n.offsetWidth;
  n.classList.add("pulse");
  remember(d);
}
function displayProof(d) {
  $("timeline").replaceChildren();
  const [before,,after]=d.steps.map(s=>s.body);
  for (const [idx,s] of d.steps.entries()) {
    const block=el("article","",s.status===200?"":"failed");
    const head=el("div","","row");
    head.append(el("b",["正常核算","Analyst 已停止","重启后重算"][idx]),el("strong","HTTP "+s.status));
    const description=s.body.result
      ? "Analyst PID "+s.body.result.analyst.pid+"　成本 "+money(s.body.result.cost)
      : "Planner 拒绝报价，未返回旧结果";
    block.append(head,el("p",description),el("small",s.time.slice(11,23)+"  /  "+s.body.trace_id.slice(0,8)));
    $("timeline").append(block);
    remember(s.body,s.status);
  }
  put("outcome",d.passed
    ? "验证通过　Planner PID "+before.planner.pid+" 保持不变，Analyst PID "+before.result.analyst.pid+" → "+after.result.analyst.pid+"，恢复后结论一致。"
    : "验证未通过，请检查实验记录。");
  $("outcome").classList.toggle("fail",!d.passed);
  $("proof").hidden=false;
  download("saveProof",d,"recovery-"+d.probe_id);
}
function busy(flag) {
  pending=flag;
  document.querySelectorAll("form input,form button,#options button,#probe").forEach(e=>e.disabled=flag);
}
function setAndRun(people,budget) {
  $("people").value=people;
  $("budget").value=budget;
  run();
}
async function run(mode="plan") {
  if (pending) return;
  busy(true);
  const probe=mode==="recovery", init=mode==="latest";
  $("notice").hidden=!probe;
  $("error").hidden=true;
  if (probe) {
    $("people").value=18; $("budget").value=1100;
    $("proof").hidden=$("report").hidden=$("download").hidden=true;
    put("notice","正在实测。启动器将停止本次 Analyst，向 Planner 发送请求，再重启 Analyst 并复核结果…");
  }
  try {
    const body={people:$("people").valueAsNumber,budget:$("budget").valueAsNumber};
    const headers={"Content-Type":"application/json"};
    if (probe) headers["X-Demo-Action"]="recovery";
    const response=await fetch("/"+mode,init?{}:{method:"POST",headers,body:JSON.stringify(body)});
    const d=await response.json();
    if (!response.ok) throw Error("HTTP "+response.status+"　"+d.error);
    $("notice").hidden=true;
    if (!d) return;
    if (init) {
      $("people").value=d.task.input.people;
      $("budget").value=d.task.input.budget;
    }
    if (probe) {
      displayProof(d);
      if (d.passed) render(d.steps[2].body);
      $("lab").scrollIntoView({block:"nearest"});
    } else {
      $("proof").hidden=true;
      render(d);
    }
  } catch(err) {
    $("notice").hidden=$("report").hidden=$("download").hidden=true;
    $("error").hidden=false; put("error",err.message);
  } finally { busy(false); }
}
$("form").onsubmit=e=>{e.preventDefault();run()};
$("restore").onclick=()=>setAndRun(18,1100);
$("probe").onclick=()=>run("recovery");
$("close").onclick=()=>$("raw").close();
$("form").oninput=()=>{
  if (!latest) return;
  $("notice").hidden=false;
  put("notice","输入已修改。下方展示上次结果，请点击「发起核算」更新。");
  $("download").hidden=true;
};
fetch("/mode").then(r=>r.json()).then(d=>{ $("lab").hidden=!d.managed; });
run("latest");

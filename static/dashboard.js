const $ = id => document.getElementById(id);
const usd = cents => cents == null ? "—" : "$" + (cents / 100).toFixed(2);
const sum = (list, key) => list.reduce((n, item) => n + item[key], 0);
const colors = {Northline:"#00856c", Bluepeak:"#6956dc", Cedar:"#df8422"};
const esc = value => String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
let products = [], selected, eventsList = [], historyRows = [];

async function get(path) {
  const result = await fetch("/api/" + path);
  if (!result.ok) throw Error("Request failed (" + result.status + ")");
  return result.json();
}
function fail(error) {
  $("error").hidden = false;
  $("error").textContent = error.message + ". Reload to retry.";
}
function showMetrics() {
  const metrics = [
    ["Products tracked", products.length, "M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10"],
    ["Seller offers", sum(products,"sellers"), "M4 11v10h16V11 M2 11l3-8h14l3 8z M9 21v-6h6v6"],
    ["Price drops", sum(products,"drops"), "M2 5l7 7 4-4 9 10 M15 18h7v-7"],
    ["Out of stock", products.filter(p=>!p.units).length, "M12 3L2 21h20z M12 9v5 M12 17v1"]
  ];
  $("metrics").innerHTML = metrics.map(([label,n,path]) =>
    `<article>${label}<span class="icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"><path d="${path}"/></svg></span><strong>${n}</strong></article>`).join("");
}
function table() {
  const term = $("search").value.toLowerCase();
  const category = $("category").value;
  $("rows").innerHTML = products.filter(p => (!category || p.category === category) &&
    (p.name+" "+p.sku).toLowerCase().includes(term)).map(p =>
    `<tr data-sku="${p.sku}" class="${selected===p.sku?"selected":""}"><td><button>${esc(p.name)}<small>${p.sku}</small></button></td>
    <td>${esc(p.category)}</td><td><b>${usd(p.best)}</b></td><td>${p.drops} of ${p.sellers}</td>
    <td>${p.units} units</td><td>${p.units?'<span class="ok">In stock</span>':'<span class="warn">Out of stock</span>'}</td></tr>`).join("") || '<tr><td colspan="6">No matching products</td></tr>';
}
function chart() {
  if (!historyRows.length) return;
  const dates = [...new Set(historyRows.map(r=>r.day))].slice(-Number($("range").value));
  const rows = historyRows.filter(r=>dates.includes(r.day));
  const sellers = [...new Set(rows.map(r=>r.seller))];
  const width = Math.max(270, $("chart").clientWidth), height = width<400?185:216;
  const prices = rows.map(r=>r.cents/100);
  const low = Math.floor(Math.min(...prices)/5)*5;
  const step = Math.max(1,Math.ceil((Math.max(...prices)-low)/4));
  const x = i => 46 + (width-71)*i/Math.max(1,dates.length-1);
  const y = value => 12+(height-45)*(1-(value-low)/(4*step));
  let svg = `<svg role="img" aria-label="Daily seller prices in USD" viewBox="0 0 ${width} ${height}" fill="#6a7a84" font-size="11">`;
  for(let i=0;i<5;i++){
    const val = low+i*step;
    svg+=`<text x="0" y="${y(val)+4}">$${val}</text><path d="M42 ${y(val)}H${width-12}" stroke="#dfe6e9" stroke-dasharray="4 4"/>`;
  }
  dates.forEach((date,i)=>{
    if(i % Math.ceil(dates.length/(width<450?4:8))===0)
      svg+=`<text text-anchor="middle" x="${x(i)}" y="${height-7}">${date.slice(5).replace("-","/")}</text>`;
  });
  for(const seller of sellers){
    const color=colors[seller] || "#536578";
    const points=rows.filter(r=>r.seller===seller).map(r=>[x(dates.indexOf(r.day)),y(r.cents/100),r]);
    svg+=`<polyline fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round" points="${points.map(([a,b])=>a+","+b).join(" ")}"/>`;
    for(const [a,b,r] of points)
      svg+=`<circle cx="${a}" cy="${b}" r="3.6" fill="${color}" stroke="white"><title>${esc(seller)} · ${r.day} · ${usd(r.cents)}</title></circle>`;
  }
  $("chart").innerHTML=svg+"</svg>";
  $("legend").innerHTML=sellers.map(s=>`<span><i class="dot" style="background:${colors[s]}"></i>${esc(s)}</span>`).join("");
}
async function choose(sku) {
  selected=sku;
  table();
  const prefix="products/"+sku+"/";
  const [series,offers]=await Promise.all([get(prefix+"history"),get(prefix+"comparison")]);
  if(selected!==sku) return;
  historyRows=series;
  $("product").textContent=products.find(p=>p.sku===sku).name+" · "+sku;
  chart();
  $("sellers").innerHTML=offers.map(o=>{
    const color=colors[o.seller];
    const change=o.change===null?"No prior price":o.change===0?"Unchanged":(o.change<0?"↓ ":"↑ ")+usd(Math.abs(o.change));
    return `<div class="offer"><span class="avatar" style="color:${color};background:${color}15">${esc(o.seller[0])}</span>
      <div><b>${esc(o.seller)}</b><small>${o.qty?o.qty+" units":"Out of stock"} · Δ ${o.stock_change??"—"}</small></div>
      <div><b>${usd(o.cents)}</b><small class="${o.change<0?"down":""}">${change}</small></div></div>`;
  }).join("");
  const available=offers.filter(o=>o.qty);
  $("insight").textContent=available.length>1?"Price gap · "+usd(available.at(-1).cents-available[0].cents)+" across available sellers":available.length?"One seller has stock":"No available offers";
}
function logs() {
  $("activity").innerHTML=eventsList.filter(e=>!$("issues").checked || e.detail || e.skipped).map(e=>
    `<tr><td>${e.day}</td><td>${e.collected}</td><td>${e.source==="store"?"Store · HTML":"Market · JSON"}</td><td>${e.added}</td><td>${e.skipped}</td><td>${e.rejected}</td><td><span class="${e.detail?"warn":"ok"}">${esc(e.detail || "Complete")}</span></td></tr>`).join("") || '<tr><td colspan="7">No issues found</td></tr>';
}
function view(log) {
  $("events").hidden=!log;
  $("home").hidden=log;
  $("logs").classList.toggle("active",log);
  $("overview").classList.toggle("active",!log);
  $("heading").textContent=log?"Collection log":"Market overview";
  $("subtitle").textContent=log?"Latest 50 source runs · duplicate and validation checks":"Snapshot · "+products[0].day+"   /   USD · Changes vs previous observation";
  if(!log) chart();
}
async function init(){
  [products,eventsList]=await Promise.all([get("products"),get("events")]);
  if(!products.length) throw Error("No observations collected");
  for(const cat of new Set(products.map(p=>p.category))) $("category").add(new Option(cat,cat));
  $("category").onchange=$("search").oninput=table;
  $("range").onchange=chart;
  $("rows").onclick=e=>{
    const row=e.target.closest("[data-sku]");
    if(row) choose(row.dataset.sku).catch(fail);
  };
  $("logs").onclick=()=>view(true);
  $("overview").onclick=()=>view(false);
  $("issues").onchange=logs;
  window.addEventListener("resize",chart);
  showMetrics(); logs(); view(false);
  await choose(products[0].sku);
}
init().catch(fail);

// Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
'use strict';
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const broker = params.get('broker') || `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.hostname || 'localhost'}:9001`;
const topic = params.get('topic') || 'RV/FUEL';
let emergencyView = false, manual = false;
let last = null, received = 0, connected = false, expanded = false;
const finite = n => typeof n === 'number' && Number.isFinite(n);
const fmt = (n, digits=0) => finite(n) ? n.toFixed(digits) : '—';
const fuelPercent = n => finite(n) ? (n>0 && n<1 ? '<1%' : fmt(n)+'%') : '—';
const arrivalPercent = s => String(s.arrival_risk || '').toUpperCase() === 'UNREACHABLE' ? 'Beyond range' : (finite(s.conservative_pct)?(s.conservative_pct>0&&s.conservative_pct<1?'<1':String(Math.floor(s.conservative_pct)))+'%':'—');
function stationLabel(s) {
  const useful = v => typeof v==='string' && v.trim() && !/^(unnamed|unknown|fuel station$)/i.test(v.trim());
  return [s.brand,s.name,s.address].find(useful) || 'Fuel location — details';
}
function showDetails(s) {
  $('detailsTitle').textContent=stationLabel(s);
  const fields=$('detailFields'); fields.replaceChildren();
  const values=[['Name',s.name],['Brand',s.brand],['Address',[s.address,s.city,s.state].filter(Boolean).join(', ')],['Station number',s.ref],['Estimated distance',finite(s.road_miles)?fmt(s.road_miles,1)+' mi':null],['Estimated arrival fuel',arrivalPercent(s)],['Gasoline evidence',s.gasoline],['RV access evidence',({rv_amenity:'RV amenity reported',likely:'Likely; not verified',unknown:'Unverified',restricted:'Restricted'})[s.rv_access]||s.rv_access],['Opening hours',s.opening_hours],['Coordinates',finite(s.latitude)&&finite(s.longitude)?`${s.latitude.toFixed(6)}, ${s.longitude.toFixed(6)}`:null]];
  for(const [label,value] of values){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=value||'Unavailable';fields.append(dt,dd);}
  if(!$('details').open) $('details').showModal();
}
function rows(id, stations, limit, message, heading=null) {
  const body = $(id); body.replaceChildren();
  if (!stations.length) { const tr=body.insertRow(); const td=tr.insertCell(); td.colSpan=3; td.textContent=message; return; }
  for (const s of stations.slice(0,limit)) {
    const tr=body.insertRow(); const name=tr.insertCell();
    if((id==='nearby' || id==='ahead' && emergencyView) && finite(heading) && finite(s.bearing)) {
      const arrow=document.createElement('span'); arrow.className='direction';
      const relative=((s.bearing-heading)%360+360)%360;
      arrow.textContent=['↑','↗','→','↘','↓','↙','←','↖'][Math.round(relative/45)%8];
      arrow.title='Relative geographic direction, not driving directions'; name.append(arrow);
    }
    const button=document.createElement('button'); button.type='button'; button.className='station-button'; button.textContent=stationLabel(s); button.addEventListener('click',()=>showDetails(s)); name.append(button);
    const place=document.createElement('span'); place.className='place'; place.textContent=[s.city,s.state].filter(Boolean).join(', '); if(s.tier>=3) place.textContent += ' • RV access unverified'; name.append(place);
    tr.insertCell().textContent=finite(s.road_miles)?fmt(s.road_miles)+' mi':'—';
    const arrival=tr.insertCell();
    const level=String(s.arrival_risk || 'UNKNOWN').toUpperCase();
    arrival.textContent=arrivalPercent(s);
    if(level==='UNREACHABLE') { arrival.textContent='Beyond range'; arrival.className='critical'; continue; }
    arrival.className=['LOW','MODERATE','HIGH','CRITICAL'].includes(level)?level.toLowerCase():'unknown';
  }
}
function render() {
  const age=last ? (Date.now()-Date.parse(last.dateTime))/1000 : Infinity;
  const fresh=connected && last && age>=-5 && age<=15 && Date.now()-received<=15000;
  const f=fresh ? last.fuel || {} : {};
  const fuelOK=fresh && (last.fuelValid===true || (last.simulation===true && last.simulatedFuelValid===true));
  const gpsOK=fresh && last.gpsValid===true && last.status==='OK';
  $('connection').className=connected?'online':'';
  $('connection').textContent=typeof mqtt==='undefined'?'MQTT LIBRARY MISSING':connected?'● MQTT':'● MQTT OFFLINE';
  $('banner').textContent=!fresh ? (connected?'WAITING FOR FRESH DATA':'CONNECTION LOST / WAITING') : last.simulation?'SIMULATION — NOT ACTUAL FUEL':!fuelOK?'FUEL DATA UNAVAILABLE':!gpsOK?'GPS UNAVAILABLE':'LIVE FUEL ADVISORY';
  $('fuel').textContent=fuelOK&&finite(f.percent)?fuelPercent(f.percent):'—';
  $('gauge').hidden=!fuelOK||!finite(f.percent); $('gauge').value=finite(f.percent)?f.percent:0;
  $('reserveLabel').textContent=finite(f.reservePercent)?`Miles to ${f.reservePercent}% reserve`:'Miles to reserve';
  $('reserve').textContent=fuelOK?fmt(f.conservativeRangeToReserve):'—'; $('empty').textContent=fuelOK?fmt(f.conservativeRangeToEmpty):'—'; $('mpg').textContent=fuelOK?fmt(f.mpg,1):'—';
  const warnings={NORMAL:['NORMAL','low'],'PLAN STOP':['PLAN FUEL STOP','moderate'],'REFUEL SOON':['REFUEL SOON','moderate'],RESERVE:['BELOW RESERVE','high'],CRITICAL:['CRITICAL FUEL','critical']};
  const warning=fuelOK?(warnings[f.warning]||['FUEL STATUS UNKNOWN','unknown']):['FUEL DATA UNAVAILABLE','unknown'];
  $('fuelWarning').textContent=warning[0]; $('fuelWarning').className=warning[1];
  $('gauge').style.color={low:'#a8dfb2',moderate:'#ffe18a',high:'#ffb06e',critical:'#ff9696',unknown:'#c8d4df'}[warning[1]];
  const st=gpsOK&&fuelOK?last.stations||{}:{};
  $('notice').textContent=!fresh?'Advisory data unavailable':!gpsOK?'GPS unavailable — station suggestions cleared':!fuelOK?'Fuel data unavailable':st.status==='reserve_required'?'No known fuel stop before reserve':st.status==='no_reachable_trusted_candidate'?'No reachable trusted station found':last.heading==null?'No driving heading — nearby search only':'';
  if(st.emergencyStatus!=="normal") manual=false;
  emergencyView = ['emergency','no_range','no_ahead'].includes(st.emergencyStatus) || manual;
  if(!gpsOK||!fuelOK) { manual=false; emergencyView=false; }
  const ahead=manual?(st.other||[]):emergencyView?(st.emergencyStatus==='no_range'?st.beyondRange||[]:st.emergency||[]):Array.isArray(st.ahead)?st.ahead:[];
  if(st.emergencyStatus==='no_range'){ $('fuelWarning').textContent='NO KNOWN STATIONS IN RANGE'; $('fuelWarning').className='critical'; $('notice').textContent='Find a safe place to stop; arrange roadside assistance. Listed stations are beyond estimated range.'; }
  else if(st.emergencyStatus==='emergency'){ $('fuelWarning').textContent='FUEL STOP URGENT'; $('fuelWarning').className='critical'; $('notice').textContent='Emergency options — verify gasoline and RV access.'; }
  else if(st.emergencyStatus==='no_ahead') $('notice').textContent='No known fuel stops ahead — alternatives in all directions.';
  $('other').hidden=!gpsOK||!fuelOK||st.emergencyStatus!=='normal'||!Array.isArray(st.other)||!st.other.length;
  $('other').textContent=manual?'Trusted stations':'Show other stations';
  const total=emergencyView?(manual?st.otherCount:st.emergencyStatus==='no_range'?ahead.length:st.emergencyCount)??ahead.length:Number.isInteger(st.aheadCount)?st.aheadCount:ahead.length;
  if(!gpsOK||!fuelOK||ahead.length<=3) expanded=false;
  $('aheadTitle').textContent=gpsOK&&fuelOK?`STATIONS AHEAD (${total})`:'STATIONS AHEAD';
  const toggle=$('expandAhead');
  if(emergencyView) $('aheadTitle').textContent=st.emergencyStatus==='no_range'?'BEYOND ESTIMATED RANGE':`${manual?'OTHER STATIONS':st.emergencyStatus==='emergency'?'EMERGENCY FUEL OPTIONS':'FUEL OPTIONS'} (${total})`;
  toggle.disabled=ahead.length<=3;
  toggle.textContent=expanded?'Show less':`Show more (${ahead.length-3})`;
  toggle.setAttribute('aria-expanded',String(expanded));
  $('aheadWrap').classList.toggle('expanded',expanded);
  if(expanded&&total>ahead.length) $('aheadTitle').textContent+=` — ${ahead.length} available`;
  rows('ahead',ahead,expanded?ahead.length:3,gpsOK&&fuelOK?'No ahead suggestions':'Unavailable',last?.heading);
  $('nearbySection').hidden=emergencyView;
  if((!gpsOK||!fuelOK)&&$('details').open) $('details').close();
  rows('nearby',Array.isArray(st.nearby)?st.nearby:[],2,gpsOK&&fuelOK?'No nearby alternatives':'Unavailable',gpsOK?last.heading:null);
}
$('other').addEventListener('click',()=>{manual=!manual;expanded=false;render();});
$('expandAhead').addEventListener('click',()=>{expanded=!expanded;render();if(!expanded)$('aheadWrap').scrollTop=0;});
render(); setInterval(render,1000);
if(typeof mqtt==='undefined') { $('connection').textContent='MQTT library missing'; $('banner').textContent='Install local mqtt.min.js'; } else {
  const client=mqtt.connect(broker,{reconnectPeriod:2000,connectTimeout:5000,clean:true});
  client.on('connect',()=>{connected=true;last=null;client.subscribe(topic);render();});
  for(const event of ['close','offline','error']) client.on(event,()=>{connected=false;last=null;render();});
  client.on('message',(t,p)=>{if(t!==topic)return;try{const d=JSON.parse(p.toString());if(!d||typeof d!=='object'||!Number.isFinite(Date.parse(d.dateTime)))throw Error('invalid payload');last=d;received=Date.now();}catch(e){last=null;}render();});
}

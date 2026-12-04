'use strict';
const $ = s => document.querySelector(s);
const token = $('meta[name="csrf-token"]').content;
const main = $('#main');
let folder='inbox', query='', current=null, draftId=null, dirty=false, saving=null, saveTimer=null, lastStatus='', page='list', configCache=null, stopped=false, webMode=false, smtpReady=true;
const labels={inbox:'Bandeja de entrada',drafts:'Borradores',sent:'Enviados',outbox:'Envíos pendientes',archive:'Archivo local'};
const states={accepted:'Aceptado por SMTP',uncertain:'Resultado incierto · No reenviar',failed:'No enviado',preparing:'Preparando envío',sending:'Envío en curso'};
const esc = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function notice(text,error=false){$('#notice').textContent=text;$('#notice').className=error?'error':'';$('#notice').hidden=!text;}
async function api(path,options={}){
  const headers={'X-CSRF-Token':token,...options.headers};
  if(options.body && !(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body);}
  const response=await fetch('/api/'+path,{...options,headers,cache:'no-store'});
  if(response.status===401){stopped=true;notice('Tu sesión terminó. Recargá la página para ingresar nuevamente. Conservá cualquier texto que todavía no se haya guardado.',true);throw Error('Tu sesión terminó. Recargá para volver a ingresar.');}
  if(!response.ok){let detail;try{detail=(await response.json()).detail;}catch{detail='No se pudo completar la operación. Recargá la aplicación y volvé a intentar.';}throw Error(typeof detail==='string'?detail:'Revisá los campos.');}
  return options.raw?response:response.json();
}
async function action(fn){try{await fn();}catch(error){notice(error.message,true);}}
function selectNav(name){document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('selected',b.dataset.folder===name||b.id===name));}
async function leave(){$('#body-view iframe')?._observer?.disconnect();clearTimeout(saveTimer);if(dirty||saving)await saveDraft(false);draftId=null;current=null;}
async function list(newFolder=folder){await leave();folder=newFolder;page='list';selectNav(folder);await renderList();}
async function renderList(){
  const rows=await api('messages?folder='+encodeURIComponent(folder)+'&q='+encodeURIComponent(query));
  if(page!=='list')return;
  main.innerHTML=`<div class="pane-head"><h2>${labels[folder]}</h2><span class="muted">${rows.length} mensajes${query?' · búsqueda activa':''}</span></div>`;
  if(folder==='outbox')main.innerHTML+='<div class="document note">Un resultado incierto puede haber sido aceptado por el servidor. No hay reintentos automáticos. Verificá el resultado antes de redactar otro envío.</div>';
  if(!rows.length){main.innerHTML+=`<div class="empty"><h3>${query?'Sin coincidencias':'No hay mensajes en esta carpeta'}</h3><p>${folder==='inbox'?'Configurá tu cuenta y presioná Recibir correo. Los originales seguirán en la UNS.':'Los mensajes aparecerán aquí cuando los guardes.'}</p></div>`;return;}
  main.innerHTML+='<table class="mail-table"><thead><tr><th>Asunto</th><th>Remitente / destinatario</th><th class="date">Fecha</th></tr></thead><tbody>'+rows.map(r=>`<tr class="${r.unread?'unread':''}"><td><button data-open="${r.id}">${r.starred?'Destacado · ':''}${esc(r.subject||'(Sin asunto)')}</button>${r.state?`<br><span class="state">${esc(states[r.state]||r.state)}</span>`:''}</td><td>${esc(folder==='sent'||folder==='drafts'?r.recipients:r.sender)}</td><td class="date">${esc(r.date||new Date(r.created).toLocaleString('es-AR'))}</td></tr>`).join('')+'</tbody></table>';
  main.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>action(()=>openMessage(b.dataset.open)));
}
async function download(path,name){const response=await api(path,{method:path==='backup'?'POST':'GET',raw:true});const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function openMessage(id){
  await leave();const msg=await api('messages/'+id);if(msg.info.folder==='drafts'){await compose(msg);return;}
  current=msg;page='message';if(msg.info.unread)await api('messages/'+id,{method:'PATCH',body:{unread:false}});
  main.innerHTML=`<article class="document"><div class="actions"><button id="back">Volver</button><button id="reply">Responder</button><button id="reply-all">Responder a todos</button><button id="star">${msg.info.starred?'Quitar destacado':'Destacar'}</button><button id="archive">${msg.info.archived?'Volver a Entrada':'Archivar localmente'}</button><button id="unread">Marcar no leído</button></div>${msg.info.state?`<p class="note">${esc(states[msg.info.state]||msg.info.state)}. ${msg.info.state==='accepted'?'La aceptación por SMTP no confirma la entrega final.':msg.info.state==='uncertain'?'No reenvíes sin comprobar el resultado.':''}</p>`:''}<div class="message-head"><h2>${esc(msg.subject)}</h2><dl><dt>De:</dt><dd>${esc(msg.sender)}</dd><dt>Para:</dt><dd>${esc(msg.to)}</dd>${msg.cc?`<dt>CC:</dt><dd>${esc(msg.cc)}</dd>`:''}${msg.info.bcc?`<dt>CCO local:</dt><dd>${esc(msg.info.bcc)}</dd>`:''}<dt>Fecha:</dt><dd>${esc(msg.date)}</dd></dl></div><div class="actions"><button id="original">Guardar original .eml</button><button id="reading" aria-pressed="true">Lectura cómoda</button><button id="plain" aria-pressed="false">Texto plano</button><label class="reader-size">Tamaño de letra <select id="reader-size"><option value="small">Pequeña</option><option value="normal">Normal</option><option value="large">Grande</option></select></label></div><div id="body-view"></div><section class="attachments"><h3>Adjuntos (${msg.attachments.length})</h3><ul>${msg.attachments.map(a=>`<li><button data-download="${a.index}">${esc(a.name)}</button> <span class="muted">${Math.ceil(a.size/1024)} KB</span></li>`).join('')||'<li>Sin adjuntos.</li>'}</ul><p class="muted">Los adjuntos se guardan mediante el navegador. No se abren automáticamente.</p></section></article>`;
  if(msg.links?.length){
    const section=document.createElement('section');section.className='message-links';
    const heading=document.createElement('h3');heading.textContent='Enlaces del mensaje';section.append(heading);
    const note=document.createElement('p');note.className='muted';note.textContent='Se abren solo cuando hacés clic, en otra pestaña. Revisá el dominio de destino antes de ingresar datos.';section.append(note);
    const links=document.createElement('ul');
    for(const link of msg.links){
      // Defense in depth: only absolute web URLs can leave the isolated message.
      let url;try{url=new URL(link.url);}catch{continue;}
      if(!['https:','http:'].includes(url.protocol)||url.username||url.password)continue;
      const item=document.createElement('li');const a=document.createElement('a');
      a.href=link.url;a.textContent=link.label;a.title=link.url;a.onclick=e=>{e.preventDefault();reviewLink(link);};
      const host=document.createElement('span');host.className='muted';host.textContent=' · '+url.host;
      item.append(a,host);links.append(item);
    }
    section.append(links);$('#body-view').after(section);
  }
  $('#back').onclick=()=>action(()=>list());
  $('#reply').onclick=()=>action(()=>reply(id,false));$('#reply-all').onclick=()=>action(()=>reply(id,true));
  $('#star').onclick=()=>action(async()=>{await api('messages/'+id,{method:'PATCH',body:{starred:!msg.info.starred}});await openMessage(id);});
  $('#archive').disabled=msg.info.folder!=='inbox';$('#archive').onclick=()=>action(async()=>{await api('messages/'+id,{method:'PATCH',body:{archived:!msg.info.archived}});await list();});
  $('#unread').onclick=()=>action(async()=>{await api('messages/'+id,{method:'PATCH',body:{unread:true}});await list();});
  $('#original').onclick=()=>action(()=>download('messages/'+id+'/eml',id+'.eml'));
  main.querySelectorAll('[data-download]').forEach(b=>b.onclick=()=>action(()=>download('messages/'+id+'/attachment/'+b.dataset.download,msg.attachments[Number(b.dataset.download)].name)));
  setupReader(msg);
}
function reviewLink(link){
  let url;try{url=new URL(link.url);}catch{return;}
  if(!['https:','http:'].includes(url.protocol)||url.username||url.password)return;
  const dialog=document.createElement('dialog');dialog.className='link-review';
  dialog.innerHTML='<h2>Revisar enlace</h2><p>Vas a salir del correo y abrir este sitio:</p><p><strong id="link-host"></strong></p><label>Dirección completa<input id="link-url" readonly></label><p class="muted">El texto del mensaje no garantiza la identidad del sitio. Revisá el dominio antes de continuar.</p><div class="actions"><a class="download" id="link-open" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">Abrir en otra pestaña</a><button id="link-copy">Copiar enlace</button><button id="link-cancel">Cancelar</button></div><p id="link-copy-status" role="status"></p>';
  dialog.querySelector('#link-host').textContent=url.host;
  const input=dialog.querySelector('#link-url');input.value=link.url;
  const open=dialog.querySelector('#link-open');open.href=link.url;open.onclick=()=>dialog.close();
  dialog.querySelector('#link-copy').onclick=async()=>{try{await navigator.clipboard.writeText(link.url);dialog.querySelector('#link-copy-status').textContent='Enlace copiado.';}catch{input.focus();input.select();dialog.querySelector('#link-copy-status').textContent='Presioná Ctrl+C para copiar la dirección seleccionada.';}};
  dialog.querySelector('#link-cancel').onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
  document.body.append(dialog);dialog.showModal();
}
function setupReader(msg){
  const reading=msg.reading||{markup:'<pre>'+esc(msg.body)+'</pre>',text:msg.body,links:msg.links||[]};
  let size='normal';try{size=localStorage.getItem('correo-reader-size')||size;}catch{}
  if(!['small','normal','large'].includes(size))size='normal';
  const select=$('#reader-size');select.value=size;
  function show(plain=false){
    const view=$('#body-view');view.querySelector('iframe')?._observer?.disconnect();view.className='reader-view '+size;
    $('#reading').setAttribute('aria-pressed',String(!plain));$('#plain').setAttribute('aria-pressed',String(plain));
    if(plain){const pre=document.createElement('pre');pre.className='body';pre.textContent=reading.text;view.replaceChildren(pre);return;}
    const frame=document.createElement('iframe');frame.className='comfortable-reader';frame.title='Lectura cómoda del mensaje';
    // Same-origin access is used only by our parent UI. Sender scripts remain disabled.
    frame.setAttribute('sandbox','allow-same-origin');frame.referrerPolicy='no-referrer';
    frame.onload=()=>{
      const doc=frame.contentDocument;if(!doc)return;
      doc.body.className=size;
      doc.querySelectorAll('button[data-link]').forEach(button=>{button.onclick=()=>{const link=reading.links[Number(button.dataset.link)];if(link)reviewLink(link);};});
      const resize=()=>{if(frame.isConnected)frame.height=String(Math.min(16000,Math.max(140,doc.body.scrollHeight+20)));};
      resize();const observer=new ResizeObserver(()=>{if(frame.isConnected)resize();else observer.disconnect();});observer.observe(doc.body);
      frame._observer=observer;
    };
    view.querySelector('iframe')?._observer?.disconnect();
    frame.srcdoc='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'none\'; style-src \'self\'; img-src \'none\'; connect-src \'none\'; form-action \'none\'; base-uri \'none\'"><link rel="stylesheet" href="/reader.css"></head><body>'+reading.markup+'</body></html>';
    view.replaceChildren(frame);
  }
  select.onchange=()=>{size=select.value;try{localStorage.setItem('correo-reader-size',size);}catch{}show($('#plain').getAttribute('aria-pressed')==='true');};
  $('#reading').onclick=()=>show(false);$('#plain').onclick=()=>show(true);show();
}
async function reply(id,all){const d=await api('messages/'+id+'/reply?all='+all,{method:'POST'});await compose(await api('messages/'+d.id));}
async function compose(msg=null){
  await leave();page='compose';selectNav('drafts');
  if(!msg){const info=await api('drafts',{method:'POST',body:{}});msg=await api('messages/'+info.id);}
  draftId=msg.info.id;current=msg;const d=msg.info.draft;
  main.innerHTML=`<section class="document"><h2>Redactar mensaje</h2><div class="actions"><button class="primary" id="send">Enviar ahora</button><button id="save-draft">Guardar borrador</button><button id="close-draft">Cerrar</button><span id="draft-status" class="draft-info">Borrador guardado</span></div><form id="draft-form">${['to','cc','bcc','subject'].map((key,i)=>`<div class="form-row"><label for="draft-${key}">${['Para','CC','CCO','Asunto'][i]}</label><input id="draft-${key}" name="${key}" value="${esc(d[key])}"></div>`).join('')}<label for="draft-body">Mensaje</label><textarea id="draft-body" name="body" class="compose-body">${esc(d.body)}</textarea></form><label for="files">Agregar adjuntos (hasta 25 MB en total)</label><input id="files" type="file" multiple><ul id="draft-attachments" class="attachment-list"></ul><p class="muted">Los borradores se guardan automáticamente mientras escribís. El envío requiere presionar Enviar ahora. CCO se excluye de los encabezados entregados.</p></section>`;
  renderDraftAttachments(msg.attachments);
  if(!smtpReady){$('#send').disabled=true;$('#send').title='SMTP no se autenticó. Volvé a iniciar sesión para comprobarlo.';}
  $('#draft-form').oninput=()=>{dirty=true;$('#draft-status').textContent='Cambios sin guardar…';clearTimeout(saveTimer);saveTimer=setTimeout(()=>action(()=>saveDraft(false)),1200);};
  $('#draft-form').onsubmit=e=>e.preventDefault();
  $('#save-draft').onclick=()=>action(()=>saveDraft(true));$('#close-draft').onclick=()=>action(()=>list('drafts'));
  $('#files').onchange=()=>action(async()=>{await saveDraft(false);const form=new FormData();for(const f of $('#files').files)form.append('files',f);await api('drafts/'+draftId+'/attachments',{method:'POST',body:form});const updated=await api('messages/'+draftId);renderDraftAttachments(updated.attachments);$('#files').value='';notice('Adjuntos guardados con el borrador.');});
  $('#send').onclick=()=>action(async()=>{const button=$('#send');button.disabled=true;button.textContent='Enviando…';try{await saveDraft(false);const result=await api('drafts/'+draftId+'/send',{method:'POST'});notice(result.message,result.state==='uncertain');dirty=false;await list(result.state==='accepted'?'sent':'outbox');}finally{if(document.contains(button)){button.disabled=false;button.textContent='Enviar ahora';}}});
}
function renderDraftAttachments(atts){$('#draft-attachments').innerHTML=atts.map(a=>`<li>${esc(a.name)} (${Math.ceil(a.size/1024)} KB)<button type="button" data-remove="${a.index}">Quitar</button></li>`).join('');main.querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>action(async()=>{await saveDraft(false);await api('drafts/'+draftId+'/attachments/'+b.dataset.remove,{method:'DELETE'});renderDraftAttachments((await api('messages/'+draftId)).attachments);}));}
async function saveDraft(showNotice){
  if(saving)await saving;if(!draftId||!$('#draft-form'))return;
  const id=draftId;const values={...current.info.draft,...Object.fromEntries(new FormData($('#draft-form')))};const before=JSON.stringify(values);
  saving=api('drafts/'+id,{method:'PUT',body:values});
  try{await saving;const after={...current.info.draft,...Object.fromEntries(new FormData($('#draft-form')))};dirty=before!==JSON.stringify(after);$('#draft-status').textContent=dirty?'Cambios pendientes…':'Borrador guardado · '+new Date().toLocaleTimeString('es-AR');if(showNotice)notice('Borrador guardado.');}finally{saving=null;}
}
function row(label,key,value,type='text'){return `<div class="form-row"><label for="cfg-${key}">${label}</label><input type="${type}" id="cfg-${key}" name="${key}" value="${esc(value)}" ${type==='number'?'min="1" max="65535"':''}></div>`;}
async function settings(){
  await leave();page='settings';selectNav('settings');const data=await api('config');configCache=data.config;const c=data.config;
  main.innerHTML=`<section class="document"><h2>Configuración de la cuenta</h2><p class="note">Parámetros iniciales proporcionados por el usuario: mail.alu.uns.edu.ar, POP3 110 y SMTP 25, ambos con STARTTLS. El instructivo de la UNS no pudo verificarse. Primero guardá y después probá cada conexión.</p><form id="config-form"><fieldset><legend>Identidad</legend>${row('Dirección completa','address',c.address,'email')}${row('Nombre visible','display_name',c.display_name)}</fieldset>${['pop','smtp'].map(p=>`<fieldset><legend>${p==='pop'?'Recepción POP3':'Envío SMTP'}</legend>${row('Servidor',p+'_host',c[p+'_host'])}${row('Puerto',p+'_port',c[p+'_port'],'number')}${row('Usuario',p+'_user',c[p+'_user'])}<div class="form-row"><label for="cfg-${p}_tls">Seguridad</label><select id="cfg-${p}_tls" name="${p}_tls"><option value="starttls" ${c[p+'_tls']==='starttls'?'selected':''}>STARTTLS obligatorio</option><option value="ssl" ${c[p+'_tls']==='ssl'?'selected':''}>TLS implícito (SSL/TLS)</option></select></div><p class="muted">Contraseña: ${data.credentials[p]?'disponible para esta configuración':'pendiente'}. Se configura por separado, debajo.</p></fieldset>`).join('')}<fieldset><legend>Actualización mientras la aplicación está abierta</legend><label class="check"><input type="checkbox" name="auto" ${c.auto?'checked':''}> Actualizar automáticamente (requiere prueba POP3 con UIDL)</label>${row('Intervalo en minutos','interval',c.interval,'number')}<p class="muted">Mínimo 1 minuto. Ante errores se espacian los reintentos, hasta una hora. No se descarga si el servidor no ofrece UIDL.</p></fieldset><button class="primary">Guardar configuración</button></form><h3 class="section-gap">Contraseñas y diagnóstico</h3><p>Guardá primero la configuración. Introducí cada contraseña aquí, nunca en el chat. El usuario suele ser la dirección completa, incluyendo @alu.uns.edu.ar.</p>${['pop','smtp'].map(p=>`<fieldset><legend>${p.toUpperCase()}</legend><form data-password="${p}"><label for="password-${p}">Contraseña ${p.toUpperCase()}</label> <input id="password-${p}" type="password" autocomplete="new-password" required><label class="check"><input type="checkbox" id="persist-${p}"> Recordar contraseña en el almacén seguro del sistema</label><div class="inline-actions"><button>Aplicar contraseña</button><button type="button" data-test="${p}">Probar ${p==='pop'?'POP3 y UIDL':'autenticación SMTP'}</button><button type="button" data-forget="${p}">Olvidar contraseña</button></div></form></fieldset>`).join('')}<p class="muted">La prueba SMTP solo autentica: no envía mensajes. Si el sistema no puede guardar la contraseña, se conserva en memoria hasta cerrar la aplicación. TLS valida certificados y nombres de servidor.</p><p class="muted">Datos locales: ${esc(data.data_folder)}</p></section>`;
  $('#config-form').onsubmit=e=>{e.preventDefault();action(async()=>{const values=Object.fromEntries(new FormData(e.target));values.pop_port=Number(values.pop_port);values.smtp_port=Number(values.smtp_port);values.interval=Number(values.interval);values.auto=e.target.elements.auto.checked;await api('config',{method:'PUT',body:values});notice('Configuración guardada. Probá las conexiones antes de activar la actualización automática.');await settings();});};
  main.querySelectorAll('[data-password]').forEach(f=>f.onsubmit=e=>{e.preventDefault();action(async()=>{const p=f.dataset.password;const field=$('#password-'+p);try{const result=await api('credentials/'+p,{method:'PUT',body:{password:field.value,persist:$('#persist-'+p).checked}});notice(result.message);}finally{field.value='';}});});
  main.querySelectorAll('[data-test]').forEach(b=>b.onclick=()=>action(async()=>{b.disabled=true;try{notice('Probando conexión segura…');notice((await api('test/'+b.dataset.test,{method:'POST'})).message);}finally{b.disabled=false;}}));
  main.querySelectorAll('[data-forget]').forEach(b=>b.onclick=()=>action(async()=>notice((await api('credentials/'+b.dataset.forget,{method:'DELETE'})).message)));
  if(data.web_mode){
    const form=$('#config-form');for(const field of form.elements){if(field.name&&!['display_name','auto','interval','pop_port','smtp_port'].includes(field.name))field.readOnly=true;if(field.tagName==='SELECT')field.disabled=true;}
    form.onsubmit=e=>{e.preventDefault();action(async()=>{const values={...c,display_name:form.elements.display_name.value,auto:form.elements.auto.checked,interval:Number(form.elements.interval.value),pop_port:Number(form.elements.pop_port.value),smtp_port:Number(form.elements.smtp_port.value)};await api('config',{method:'PUT',body:values});await settings();notice('Configuración guardada. Probá las conexiones. Si SMTP falló al ingresar, cerrá sesión y volvé a entrar para habilitar el envío.');});};
    main.querySelectorAll('[data-password]').forEach(f=>{const fieldset=f.closest('fieldset');fieldset.replaceChildren(fieldset.querySelector('legend'),f.querySelector('[data-test]'));});
    const heading=main.querySelector('h3.section-gap');heading.textContent='Pruebas de conexión';heading.nextElementSibling.textContent='Las pruebas usan tu contraseña de sesión. SMTP solo autentica y no envía mensajes. Guardá primero los puertos.';
    main.querySelector('.note').textContent='Podés editar los puertos de tu cuenta. Servidores, usuarios y seguridad TLS permanecen administrados localmente. Para cambiar el puerto POP3, desactivá primero la actualización automática y verificá UIDL antes de reactivarla.';
  }
}
async function backups(){
  await leave();page='backups';selectNav('backups');
  main.innerHTML=`<section class="document"><h2>Respaldo y restauración</h2><p>La copia ZIP incluye configuración sin secretos, base de datos, originales .eml y metadatos locales. Contiene tu correo personal: guardala en un lugar protegido. Las contraseñas no se incluyen.</p><button id="make-backup">Guardar copia de seguridad</button><h3 class="section-gap">Restaurar una copia</h3><p>La restauración reemplaza el archivo activo. Antes conserva una carpeta con todos los datos actuales junto a la carpeta de la aplicación. La actualización automática queda apagada y deberás configurar las contraseñas nuevamente.</p><form id="restore-form"><label for="backup-file">Archivo ZIP de Correo UNS (hasta 64 MB en esta versión)</label><p><input id="backup-file" type="file" accept=".zip" required></p><label class="check"><input id="restore-consent" type="checkbox" required> Entiendo que se reemplazará el archivo activo y se conservará una copia de los datos actuales.</label><button class="danger">Restaurar respaldo</button></form><p id="restore-local" class="note" hidden>Para restaurar, detené la beta y abrí Iniciar Correo.cmd en Windows. La restauración no está habilitada desde Internet.</p></section>`;
  if(webMode){$('#restore-form').hidden=true;$('#restore-local').hidden=false;}
  $('#make-backup').onclick=()=>action(()=>download('backup','CorreoUNS-'+new Date().toISOString().slice(0,10)+'.zip'));
  $('#restore-form').onsubmit=e=>{e.preventDefault();action(async()=>{const form=new FormData();form.append('file',$('#backup-file').files[0]);const button=e.target.querySelector('button');button.disabled=true;try{notice((await api('restore',{method:'POST',body:form})).message);await backups();}finally{button.disabled=false;}});};
}
async function help(){await leave();page='help';selectNav('help');main.innerHTML=`<article class="document"><h2>Tu correo, en esta PC</h2><h3>Primeros pasos</h3><ol><li>Abrí Configuración. Completá tu dirección, nombre y los usuarios POP3 y SMTP. Guardá.</li><li>Introducí las contraseñas en sus campos locales. Podés usar la misma en ambos servicios o credenciales distintas.</li><li>Probá POP3 y SMTP por separado. Después podés activar la actualización automática.</li><li>Presioná Recibir correo. La aplicación debe seguir abierta para actualizar; en macOS aparece en la barra de menús.</li></ol><h3>Recepción y cuota de la UNS</h3><p>POP3 conserva todos los mensajes del servidor. No hay borrado remoto. Guardar los originales en esta PC no libera la cuota del buzón universitario. UIDL evita descargas duplicadas por cuenta; si falta, las descargas se detienen antes de comenzar.</p><h3>Estados y lectura</h3><p>Leído, destacado y archivado son estados locales: no se sincronizan con la UNS ni con otros equipos. La búsqueda alcanza asunto, remitente y texto del cuerpo en la carpeta elegida. La vista inicial es texto plano; el HTML se sanea y se muestra aislado, sin scripts, formularios, estilos activos ni solicitudes remotas. Las imágenes externas están bloqueadas.</p><h3>Redacción y envío</h3><p>Los borradores se guardan mientras escribís. Responder y Responder a todos conservan los encabezados de conversación. CCO se usa en el sobre SMTP, sin aparecer en el mensaje entregado. Solo Enviar ahora inicia un envío. Enviados significa aceptado por SMTP, no entregado al destinatario. Un resultado incierto queda en Envíos pendientes y nunca se reintenta automáticamente.</p><h3>Respaldo y cuidado del archivo</h3><p>Hacé copias periódicas desde Respaldo y restauración. La ruta de los datos figura en Configuración, separada del programa. Los .eml y sus archivos .json permiten reconstruir el índice SQLite al iniciar; no los modifiques mientras se ejecuta la aplicación. El archivo y los respaldos no están cifrados: dependen de la protección de tu usuario del equipo y del disco. Las contraseñas persistentes van únicamente al Llavero de macOS o al Administrador de credenciales de Windows.</p><h3>Cerrar la aplicación</h3><p>Cerrar esta pestaña no detiene la aplicación. En macOS usá el botón Salir de Correo UNS o el menú ✉ UNS → Salir. Si ejecutaste desde Terminal, presioná Ctrl+C. Antes de cerrar, esperá a que se guarde el borrador y finalicen las operaciones.</p></article>`;}
$('#compose').onclick=()=>action(()=>compose());$('#settings').onclick=()=>action(settings);$('#backups').onclick=()=>action(backups);$('#help').onclick=()=>action(help);
if($('#logout'))$('#logout').onclick=()=>action(async()=>{await leave();await api('auth/logout',{method:'POST'});stopped=true;window.location.replace('/');});
document.querySelectorAll('[data-folder]').forEach(b=>b.onclick=()=>action(()=>list(b.dataset.folder)));
$('#sync').onclick=()=>action(async()=>{notice((await api('sync',{method:'POST'})).message);await poll();});
$('#search-form').onsubmit=e=>{e.preventDefault();query=$('#search').value;action(()=>list());};
window.addEventListener('beforeunload',e=>{if(dirty||saving){e.preventDefault();e.returnValue='';}});
async function poll(){if(stopped)return;try{const s=await api('status');$('#sync').disabled=s.running;$('#progress').textContent=s.error||s.progress||'Sin actualizaciones en esta sesión.';$('#last-update').textContent=s.last_update?'Última actualización: '+new Date(s.last_update).toLocaleString('es-AR'):'';const fingerprint=JSON.stringify([s.last_update,s.downloaded,s.error]);if(fingerprint!==lastStatus&&!s.running){lastStatus=fingerprint;if(page==='list')await renderList();}if(s.error&&$('#notice').hidden)notice(s.error,true);}catch(error){$('#progress').textContent='Sin conexión con la aplicación local. Volvé a iniciarla si se cerró.';}}
action(async()=>{const c=await api('config');webMode=!!c.web_mode;if(!c.config.address){await settings();notice('Bienvenido. Configurá la cuenta y probá las conexiones. No se descargará ni enviará correo hasta que lo indiques.');}else await list();if($('#logout')){const auth=await api('auth/me');smtpReady=auth.smtp_available;if(auth.address)$('#current-account').textContent=auth.address;if(auth.warning)notice(auth.warning,true);}await poll();});
setInterval(poll,2000);

if($('#quit'))$('#quit').onclick=()=>action(async()=>{await leave();const result=await api('quit',{method:'POST'});stopped=true;$('#quit').disabled=true;notice(result.message);$('#progress').textContent='Aplicación cerrada.';});

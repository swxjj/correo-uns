'use strict';
(() => {
  let installPrompt = null, registration = null, updateRequested = false;
  const installed = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  function installHelp() {
    const dialog = document.createElement('dialog'); dialog.className = 'link-review';
    dialog.innerHTML = '<h2>Correo UNS en tu dispositivo</h2><p>Se abre como una aplicación y usa la misma cuenta y sesión.</p><p><strong>Android · Chrome:</strong> menú ⋮ → Instalar aplicación o Agregar a pantalla principal.</p><p><strong>iPhone · Safari:</strong> Compartir → Agregar a pantalla de inicio → Agregar.</p><p><strong>Windows o macOS:</strong> usá el botón de instalación de Chrome o Edge.</p><p class="note">Necesitás Internet para leer y actualizar el correo. Los mensajes no se guardan en la caché del dispositivo y la sesión vence automáticamente.</p><div class="actions"><button autofocus>Entendido</button></div>';
    dialog.querySelector('button').onclick = () => dialog.close(); dialog.onclose = () => dialog.remove();
    document.body.append(dialog); dialog.showModal();
  }
  document.querySelectorAll('[data-install]').forEach(button => {
    button.hidden = installed(); button.onclick = async () => {
      if (!installPrompt) {installHelp(); return;}
      const prompt = installPrompt; installPrompt = null; await prompt.prompt(); await prompt.userChoice;
    };
  });
  addEventListener('beforeinstallprompt', event => {event.preventDefault(); installPrompt = event;});
  addEventListener('appinstalled', () => document.querySelectorAll('[data-install]').forEach(button => button.hidden = true));
  if (!('serviceWorker' in navigator) || !isSecureContext) return;
  navigator.serviceWorker.register('/sw.js', {scope:'/', updateViaCache:'none'}).then(reg => {
    registration = reg;
    const showUpdate = () => {const panel = document.querySelector('#pwa-update'); if (panel && reg.waiting) panel.hidden = false;};
    showUpdate(); reg.addEventListener('updatefound', () => {
      const worker = reg.installing;
      worker?.addEventListener('statechange', () => {if (worker.state === 'installed' && navigator.serviceWorker.controller) showUpdate();});
    });
  }).catch(() => {});
  document.querySelector('#pwa-later')?.addEventListener('click', () => document.querySelector('#pwa-update').hidden = true);
  document.querySelector('#pwa-reload')?.addEventListener('click', () => {
    if (window.correoHasUnsavedChanges?.()) {document.querySelector('#pwa-update span').textContent = 'Guardá el borrador antes de actualizar.'; return;}
    if (registration?.waiting) {updateRequested = true; registration.waiting.postMessage('ACTIVATE_UPDATE');}
  });
  navigator.serviceWorker.addEventListener('controllerchange', () => {if (updateRequested) location.reload();});
})();

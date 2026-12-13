/**
 * Runs in <head>, before the app's JavaScript loads. Chrome can offer "install" (beforeinstallprompt) very early;
 * if nobody is listening yet the offer is lost and no Install button appears. This catches it and keeps it
 * on window.__ct360Install until the app is ready. It also registers the service worker as soon as the page loads.
 */
export const PWA_BOOT_SCRIPT = `(function(){try{
window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();window.__ct360Install=e;window.dispatchEvent(new Event('ct360-install-ready'));});
window.addEventListener('appinstalled',function(){window.__ct360Install=null;window.__ct360Installed=true;window.dispatchEvent(new Event('ct360-install-ready'));});
var local=location.hostname==='localhost'||location.hostname==='127.0.0.1';
if('serviceWorker' in navigator&&location.protocol==='https:'&&!local){window.addEventListener('load',function(){navigator.serviceWorker.register('/sw.js').catch(function(){});});}
}catch(e){}})();`;

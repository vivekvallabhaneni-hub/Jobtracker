// Runs only on the dashboard origin (see manifest). Relays the dashboard's session to the extension
// so users sign in once, on the website, and the extension follows. The extension reports back which
// account it is on, so the dashboard can show it (and flag a mismatch).
(() => {
  const FROM_DASHBOARD = 'jobtracker-dashboard';
  const send = (msg) => chrome.runtime.sendMessage(msg).catch(() => null);

  const announce = async () => {
    const info = await send({ type: 'GET_ACCOUNT' });
    window.postMessage(
      { source: 'jobtracker-extension', type: 'EXTENSION_READY', account: info?.email ?? null, signedIn: !!info?.signedIn,
        version: chrome.runtime.getManifest().version }, // lets the dashboard tell you when the extension needs a reload
      window.location.origin,
    );
  };

  window.addEventListener('message', async (event) => {
    if (event.source !== window || event.origin !== window.location.origin) return;
    const data = event.data;
    if (!data || data.source !== FROM_DASHBOARD) return;

    if (data.type === 'AUTH_TOKEN' && typeof data.token === 'string') {
      await send({ type: 'SET_AUTH', token: data.token, user: data.user || null });
      announce();
    } else if (data.type === 'LOGOUT') {
      await send({ type: 'CLEAR_AUTH' });
      announce();
    } else if (data.type === 'PING_EXTENSION') {
      announce();
    }
  });

  announce();
})();

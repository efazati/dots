// glance is Deputy's page in an app window (bin/glance). A link it opens in a
// new tab or window (a PR, a ticket, a wiki page on the web) landed in a tab of
// that same app window, where nothing else he uses is. Every such tab is
// handed to glance/opener.py on this machine, which opens it in the browser in
// use, and closed. If the opener does not answer, the tab stays: a link shown
// in the wrong window is better than a link lost.
const fresh = new Set();
async function away(tabId, url) {
  fresh.delete(tabId);
  try {
    const r = await fetch("http://127.0.0.1:21950/open", { method: "POST", headers: { "X-Glance-Open": "1" }, body: url });
    if (r.ok) chrome.tabs.remove(tabId);
  } catch (e) {}
}
chrome.webNavigation.onCreatedNavigationTarget.addListener((d) => {
  // window.open first lands on about:blank and navigates after
  if (/^https?:/.test(d.url)) away(d.tabId, d.url); else fresh.add(d.tabId);
});
chrome.webNavigation.onBeforeNavigate.addListener((d) => {
  if (d.frameId === 0 && fresh.has(d.tabId) && /^https?:/.test(d.url)) away(d.tabId, d.url);
});
chrome.tabs.onRemoved.addListener((id) => fresh.delete(id));

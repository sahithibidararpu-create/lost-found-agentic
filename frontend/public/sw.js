/* Service worker for mobile notifications (Web Push).
   Registered by index.html. Handles push messages and notification clicks
   so "Your item was found" alerts appear on the phone home/lock screen. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (e) {
    payload = { title: "Lost & Found Detective", body: event.data ? event.data.text() : "You have a new update." };
  }
  const title = payload.title || "🧳 Item found!";
  const options = {
    body: payload.body || "Tap to open Lost & Found Detective.",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    tag: (payload.data && payload.data.notification_id) || "lostfound-notification",
    data: { url: payload.url || "/", ...(payload.data || {}) },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if ("focus" in client) {
          if ("navigate" in client) client.navigate(url).catch(() => {});
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    })
  );
});
